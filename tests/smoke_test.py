"""End-to-end smoke test against a running API + MOCK worker (no GPU, no AI model).

  STORAGE_BACKEND=local MOCK_INFERENCE=1 uvicorn app.main:app   (from api/)
  STORAGE_BACKEND=local MOCK_INFERENCE=1 python worker.py        (from worker/)
  python tests/smoke_test.py http://localhost:8000 [api-key]
"""

import io
import sys
import time

import httpx
from PIL import Image

base = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
headers = {"X-API-Key": sys.argv[2]} if len(sys.argv) > 2 else {}
c = httpx.Client(base_url=base, headers=headers, timeout=30)


def wait(job_id: str, timeout: float = 120) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = c.get(f"/api/jobs/{job_id}").json()
        if j["status"] in ("succeeded", "failed", "cancelled"):
            return j
        time.sleep(1)
    raise TimeoutError(job_id)


assert c.get("/api/health").json()["ok"]
cat = c.get("/api/catalog").json()
print("models:", [m["key"] for m in cat["models"]])

# 1. image draft
r = c.post("/api/jobs", json={"kind": "t2i", "model": "zimage-turbo", "prompt": "black and yellow fintech poster", "preset": "rush-poster", "aspect": "1:1"})
assert r.status_code == 201, r.text
img = wait(r.json()["id"])
assert img["status"] == "succeeded", img
print("image ok:", img["width"], img["height"], img["output_url"])

# 2. upload + i2v draft, then approve -> final
buf = io.BytesIO()
Image.new("RGB", (900, 1600), (20, 20, 20)).save(buf, "PNG")
up = c.post("/api/uploads", files={"file": ("f.png", buf.getvalue(), "image/png")}).json()
r = c.post("/api/jobs", json={"kind": "i2v", "model": "wan22-i2v-a14b", "prompt": "investor walks through a marble lobby", "preset": "rush-luxury-follow", "input_asset": up["asset"], "seconds": 3, "post": {"interpolate_fps": 30}})
assert r.status_code == 201, r.text
draft = wait(r.json()["id"])
assert draft["status"] == "succeeded", draft
print("draft ok:", draft["width"], draft["height"], draft["frames"], "frames")
fin = c.post(f"/api/jobs/{draft['id']}/final")
assert fin.status_code == 201, fin.text
final = wait(fin.json()["id"])
assert final["status"] == "succeeded" and final["quality"] == "final" and final["seed"] == draft["seed"], final
print("final ok:", final["width"], final["height"], "same seed", final["seed"])

# 3. validation
bad = c.post("/api/jobs", json={"kind": "i2v", "model": "wan22-i2v-a14b", "prompt": "no image"})
assert bad.status_code == 422, bad.text
bad = c.post("/api/jobs", json={"kind": "t2i", "model": "wan22-i2v-a14b", "prompt": "wrong kind"})
assert bad.status_code == 422, bad.text

# 4. media is reachable
assert c.get(final["output_url"]).status_code == 200
assert c.get(final["thumb_url"]).status_code == 200
print("usage:", c.get("/api/usage").json())
print("SMOKE TEST PASSED")
