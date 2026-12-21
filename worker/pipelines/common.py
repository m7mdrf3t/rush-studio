"""Helpers shared by all model families."""

from __future__ import annotations

import inspect
import json
import logging
import os
from pathlib import Path
from typing import Any

from PIL import Image

log = logging.getLogger("studio.worker")


def call_pipe(pipe: Any, **kwargs: Any) -> Any:
    """Call a diffusers pipeline, dropping arguments its version doesn't accept.

    Pipelines differ in small ways (guidance_scale vs true_cfg_scale, image vs images); this keeps
    one call site per family and logs anything that was ignored.
    """
    params = inspect.signature(pipe.__call__).parameters
    accepts_var_kw = any(p.kind == p.VAR_KEYWORD for p in params.values())
    if accepts_var_kw:
        return pipe(**{k: v for k, v in kwargs.items() if v is not None})
    used = {k: v for k, v in kwargs.items() if k in params and v is not None}
    dropped = sorted(set(kwargs) - set(used))
    if dropped:
        log.info("pipeline %s ignores: %s", type(pipe).__name__, ", ".join(dropped))
    return pipe(**used)


def cover_resize(img: Image.Image, width: int, height: int) -> Image.Image:
    """Resize and centre-crop so the input image fills the target frame without stretching."""
    img = img.convert("RGB")
    scale = max(width / img.width, height / img.height)
    new = img.resize((max(width, round(img.width * scale)), max(height, round(img.height * scale))), Image.LANCZOS)
    left = (new.width - width) // 2
    top = (new.height - height) // 2
    return new.crop((left, top, left + width, top + height))


def offload_mode(default: str) -> str:
    """OFFLOAD=none|model|sequential. 'model' keeps big models inside one 80 GB A100 with plenty of host RAM."""
    return os.getenv("OFFLOAD", default)


def place(pipe: Any, default_offload: str) -> Any:
    mode = offload_mode(default_offload)
    if mode == "model":
        pipe.enable_model_cpu_offload()
    elif mode == "sequential":
        pipe.enable_sequential_cpu_offload()
    else:
        pipe.to("cuda")
    vae = getattr(pipe, "vae", None)
    for fn in ("enable_tiling", "enable_slicing"):
        if vae is not None and hasattr(vae, fn):
            try:
                getattr(vae, fn)()
            except Exception:  # noqa: BLE001 - optional optimisation
                pass
    return pipe


def user_lora_files(models_dir: Path, name: str) -> tuple[Path, dict]:
    """Return a LoRA file and its sidecar metadata from MODELS_DIR/loras."""
    root = models_dir / "loras"
    f = root / f"{name}.safetensors"
    if not f.is_file():
        raise FileNotFoundError(f"LoRA '{name}' not found in {root}")
    meta: dict = {}
    side = f.with_suffix(".json")
    if side.is_file():
        meta = json.loads(side.read_text("utf-8"))
    return f, meta


def apply_user_loras(pipe: Any, loras: list, models_dir: Path, two_experts: bool = False) -> tuple[list[str], list[float]]:
    """Load the job's LoRAs. For Wan 2.2 A14B (two experts) a sidecar can name a second file
    for the low-noise expert: {"transformer_2_file": "rush_style_low.safetensors"}."""
    names: list[str] = []
    scales: list[float] = []
    for ref in loras:
        path, meta = user_lora_files(models_dir, ref.name)
        adapter = f"user_{ref.name}"
        if adapter not in (getattr(pipe, "get_list_adapters", lambda: {})() or {}).get("transformer", []):
            pipe.load_lora_weights(str(path), adapter_name=adapter)
            second = meta.get("transformer_2_file")
            if two_experts and second:
                pipe.load_lora_weights(str(path.parent / second), adapter_name=f"{adapter}_2", load_into_transformer_2=True)
        names.append(adapter)
        scales.append(ref.scale)
        if two_experts and meta.get("transformer_2_file"):
            names.append(f"{adapter}_2")
            scales.append(ref.scale)
    return names, scales
