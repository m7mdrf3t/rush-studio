"""Starts the spot GPU machine when there is work (GPU_MODE=spot).

The GPU worker runs on an Azure VM scale set of spot A100s that sits at 0 machines. When a job is
queued, the API sets the scale set to 1. The machine boots, runs the worker until the queues have
been empty for EXIT_WHEN_IDLE_SECONDS, then sets the scale set back to 0 itself.

Guard rails:
  * a start is attempted at most once every START_COOLDOWN_SECONDS, so a machine that fails to boot
    can't be restarted in a tight loop;
  * the last start time is kept as a tag on the scale set, so every API replica sees it.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.request
from datetime import datetime, timezone
from typing import Optional

log = logging.getLogger("studio.launcher")

API_VERSION = "2024-07-01"
START_COOLDOWN_SECONDS = int(os.getenv("START_COOLDOWN_SECONDS", "900"))
CHECK_EVERY_SECONDS = 20

_lock = threading.Lock()
_last_check = 0.0
_last_state: dict = {"mode": os.getenv("GPU_MODE", "serverless"), "state": "unknown"}


def enabled() -> bool:
    return os.getenv("GPU_MODE", "serverless") == "spot" and bool(os.getenv("VMSS_ID"))


def _token() -> str:
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential(exclude_interactive_browser_credential=True).get_token(
        "https://management.azure.com/.default"
    ).token


def _arm(method: str, path: str, body: Optional[dict] = None) -> dict:
    url = f"https://management.azure.com{path}?api-version={API_VERSION}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {_token()}")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else {}


def _instances_state(vmss_id: str) -> str:
    try:
        vms = _arm("GET", f"{vmss_id}/virtualMachines").get("value", [])
    except Exception:  # noqa: BLE001
        return "starting"
    if not vms:
        return "starting"
    prov = vms[0].get("properties", {}).get("provisioningState", "")
    return "running" if prov == "Succeeded" else "starting"


def status(force: bool = False) -> dict:
    """GPU machine state for the UI: off, starting, running (cached for a few seconds)."""
    global _last_check, _last_state
    if not enabled():
        return {"mode": os.getenv("GPU_MODE", "serverless"), "state": "auto"}
    with _lock:
        if not force and time.time() - _last_check < CHECK_EVERY_SECONDS:
            return _last_state
        vmss_id = os.environ["VMSS_ID"]
        try:
            vmss = _arm("GET", vmss_id)
            cap = int(vmss.get("sku", {}).get("capacity", 0))
            state = "off" if cap == 0 else _instances_state(vmss_id)
            _last_state = {"mode": "spot", "state": state, "capacity": cap,
                           "last_start": vmss.get("tags", {}).get("lastStart")}
        except Exception as exc:  # noqa: BLE001
            log.warning("vmss status failed: %s", exc)
            _last_state = {"mode": "spot", "state": "unknown"}
        _last_check = time.time()
        return _last_state


def ensure_worker(queue_depth: int) -> dict:
    """Turn the GPU machine on if there is queued work and it is off."""
    if not enabled() or queue_depth <= 0:
        return status()
    vmss_id = os.environ["VMSS_ID"]
    with _lock:
        try:
            vmss = _arm("GET", vmss_id)
        except Exception as exc:  # noqa: BLE001
            log.error("cannot read scale set: %s", exc)
            return {"mode": "spot", "state": "unknown"}
        cap = int(vmss.get("sku", {}).get("capacity", 0))
        if cap > 0:
            return {"mode": "spot", "state": "starting", "capacity": cap}
        tags = dict(vmss.get("tags") or {})
        last = tags.get("lastStart")
        if last:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds()
            if age < START_COOLDOWN_SECONDS:
                log.info("start skipped: last start %.0fs ago", age)
                return {"mode": "spot", "state": "off", "retry_in": int(START_COOLDOWN_SECONDS - age)}
        tags["lastStart"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        sku = vmss["sku"]
        _arm("PATCH", vmss_id, {"sku": {"name": sku["name"], "tier": sku.get("tier", "Standard"), "capacity": 1},
                                "tags": tags})
        log.info("GPU machine started (queue depth %d)", queue_depth)
    global _last_check
    _last_check = 0.0
    return {"mode": "spot", "state": "starting", "capacity": 1}
