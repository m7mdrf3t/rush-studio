"""Writes web/src/demo/catalog.json from the real catalog, for the UI demo build (VITE_DEMO=1)."""
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from studio_common.catalog import MODELS, PRESETS  # noqa: E402

out = root / "web" / "src" / "demo" / "catalog.json"
out.parent.mkdir(parents=True, exist_ok=True)
data = {
    "models": [m.public() for m in MODELS.values()],
    "presets": [p.__dict__ for p in PRESETS.values()],
    "loras": [{"name": "rush_style_v1", "label": "ستايل RUSH", "base": "wan22-i2v-a14b", "trigger": "rushstyle", "default_scale": 0.8}],
    "daily_gpu_minutes_cap": 240,
}
out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
print("wrote", out)
