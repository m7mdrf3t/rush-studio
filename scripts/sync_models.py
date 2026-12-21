"""Download the catalog's models into the shared Hugging Face cache on the models share.

Runs once as a CPU Container Apps Job (see infra/main.bicep, job 'model-sync'), or by hand on any box
with the share mounted. After it finishes, GPU workers load everything from /models/hf with
HF_HUB_OFFLINE=1, so a cold start never waits on the internet.

  python scripts/sync_models.py                 # every model in the catalog
  python scripts/sync_models.py wan22-i2v-a14b zimage-turbo
  python scripts/sync_models.py --list
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from huggingface_hub import hf_hub_download, list_repo_files, snapshot_download  # noqa: E402

from studio_common.catalog import MODELS  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("models", nargs="*", help="catalog keys (default: all)")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    if args.list:
        for m in MODELS.values():
            print(f"{m.key:24s} {m.repo:40s} {m.licence}")
        return 0

    if os.environ.get("HF_TOKEN", "").strip().lower() in ("", "none"):
        os.environ.pop("HF_TOKEN", None)  # the infra passes "none" when no token is set
    models_dir = Path(os.getenv("MODELS_DIR", "/models"))
    os.environ.setdefault("HF_HOME", str(models_dir / "hf"))
    keys = args.models or list(MODELS)
    for key in keys:
        spec = MODELS[key]
        print(f"==> {key}: {spec.repo}", flush=True)
        snapshot_download(spec.repo, max_workers=8)
        for repo_id, which, _ in spec.draft_loras:
            kind = "i2v" if "i2v" in key else "t2v"
            files = sorted(f for f in list_repo_files(repo_id) if f.endswith(".safetensors"))
            match = [f for f in files if kind in f.lower() and which in f.lower()]
            if match:
                dst = models_dir / "speed-loras"
                dst.mkdir(parents=True, exist_ok=True)
                print(f"    speed LoRA {match[-1]}", flush=True)
                hf_hub_download(repo_id, match[-1], local_dir=dst)
    (models_dir / "loras").mkdir(parents=True, exist_ok=True)
    print("done", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
