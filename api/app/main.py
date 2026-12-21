"""RUSH Studio API: creates jobs, stores uploads, lists history and serves the web UI."""

from __future__ import annotations

import hmac
import io
import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError

from studio_common.catalog import MODELS, PRESETS, apply_preset, snap_frames
from studio_common.config import get_settings
from studio_common.schemas import Job, JobCreate, JobView, new_id, utcnow
from studio_common.storage import get_backends

from . import launcher

log = logging.getLogger("studio.api")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

settings = get_settings()
app = FastAPI(title="RUSH Studio", version="0.1.0")


# ---------------------------------------------------------------- auth

def require_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    if not settings.api_key:
        if settings.storage_backend == "azure":
            # Never run the cloud deployment open to the internet by mistake.
            raise HTTPException(503, "STUDIO_API_KEY is not configured")
        return
    if not x_api_key or not hmac.compare_digest(x_api_key, settings.api_key):
        raise HTTPException(401, "Missing or wrong API key")


# ---------------------------------------------------------------- helpers

def _view(job: Job) -> JobView:
    blobs, _, _ = get_backends()
    v = JobView(**job.model_dump())
    v.est_cost_usd = round(job.est_gpu_minutes / 60 * settings.gpu_hourly_usd, 3)
    if job.gpu_seconds:
        v.cost_usd = round(job.gpu_seconds / 3600 * settings.gpu_hourly_usd, 3)
    if job.output_key:
        v.output_url = blobs.url_for(job.output_key)
    if job.thumb_key:
        v.thumb_url = blobs.url_for(job.thumb_key)
    if job.input_asset:
        v.input_url = blobs.url_for(f"uploads/{job.input_asset}.png")
    return v


def _today_start() -> str:
    now = datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat(timespec="seconds")


def _build_job(req: JobCreate) -> Job:
    spec = MODELS[req.model]
    prof = spec.profile(req.quality)
    width, height = prof.sizes[req.aspect]
    prompt, negative = apply_preset(req.preset, req.prompt, req.negative_prompt)
    is_video = req.kind in ("t2v", "i2v")
    frames = snap_frames(req.seconds, prof.fps, spec.frame_rule, prof.max_seconds) if is_video else 0
    # Scale the GPU estimate by clip length relative to the model's reference length.
    est = prof.est_gpu_minutes
    if is_video:
        est *= max(0.4, (frames / prof.fps) / prof.max_seconds)
        if req.post.upscale == 2:
            est += 1.0
        if req.post.interpolate_fps:
            est += 0.5
    seed = req.seed if req.seed is not None else int.from_bytes(os.urandom(4), "big") & 0x7FFFFFFF
    data = req.model_dump()
    data["seed"] = seed
    return Job(
        **data,
        id=new_id("j"),
        final_prompt=prompt,
        final_negative=negative,
        width=width,
        height=height,
        frames=frames,
        fps=prof.fps if is_video else 0,
        steps=prof.steps,
        guidance=prof.guidance,
        est_gpu_minutes=round(est, 2),
    )


def _wake_gpu() -> None:
    try:
        launcher.ensure_worker(sum(_queue_depths().values()))
    except Exception as exc:  # noqa: BLE001
        log.error("could not start GPU machine: %s", exc)


# ---------------------------------------------------------------- API

@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "backend": settings.storage_backend, "time": utcnow()}


@app.get("/api/catalog", dependencies=[Depends(require_key)])
def catalog() -> dict:
    return {
        "models": [m.public() for m in MODELS.values()],
        "presets": [p.__dict__ for p in PRESETS.values()],
        "loras": list_loras(),
        "daily_gpu_minutes_cap": settings.daily_gpu_minutes_cap,
    }


def list_loras() -> list[dict]:
    """LoRAs live in MODELS_DIR/loras/<name>.safetensors with an optional <name>.json sidecar:
    {"base": "wan22-i2v-a14b", "trigger": "rushstyle", "label": "...", "default_scale": 0.8}
    """
    root = settings.models_dir / "loras"
    out: list[dict] = []
    if not root.is_dir():
        return out
    for f in sorted(root.glob("*.safetensors")):
        meta = {}
        side = f.with_suffix(".json")
        if side.is_file():
            try:
                meta = json.loads(side.read_text("utf-8"))
            except (OSError, ValueError):
                meta = {}
        out.append({"name": f.stem, **meta})
    return out


def _queue_depths() -> dict[str, int]:
    _, _, queue = get_backends()
    return {q: queue.depth(q) for q in sorted({m.queue for m in MODELS.values()})}


@app.get("/api/usage", dependencies=[Depends(require_key)])
def usage() -> dict:
    _, jobs, _ = get_backends()
    used = jobs.gpu_minutes_since(_today_start())
    depths = _queue_depths()
    gpu = launcher.status()
    # Self-heal: work is waiting but the spot machine is off (evicted, or a start was skipped).
    if launcher.enabled() and sum(depths.values()) > 0 and gpu.get("state") == "off":
        gpu = launcher.ensure_worker(sum(depths.values()))
    return {
        "today_est_gpu_minutes": round(used, 1),
        "today_est_cost_usd": round(used / 60 * settings.gpu_hourly_usd, 2),
        "gpu_hourly_usd": settings.gpu_hourly_usd,
        "cap": settings.daily_gpu_minutes_cap,
        "queues": depths,
        "gpu": gpu,
    }


@app.post("/api/uploads", dependencies=[Depends(require_key)])
async def upload(file: UploadFile = File(...)) -> dict:
    raw = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(raw) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {settings.max_upload_mb} MB")
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(400, "Upload an image (PNG, JPG or WEBP)")
    # Normalise to PNG and strip metadata (EXIF can carry location).
    img = img.convert("RGB")
    if max(img.size) > 2048:
        img.thumbnail((2048, 2048))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    asset = new_id("a")
    blobs, _, _ = get_backends()
    blobs.put_bytes(f"uploads/{asset}.png", buf.getvalue(), "image/png")
    return {"asset": asset, "width": img.width, "height": img.height, "url": blobs.url_for(f"uploads/{asset}.png")}


@app.post("/api/jobs", dependencies=[Depends(require_key)], status_code=201)
def create_job(req: JobCreate) -> JobView:
    blobs, jobs, queue = get_backends()
    if req.input_asset and not blobs.exists(f"uploads/{req.input_asset}.png"):
        raise HTTPException(400, "input_asset not found; upload the image first")
    known = {l["name"] for l in list_loras()}
    missing = [l.name for l in req.loras if l.name not in known]
    if missing:
        raise HTTPException(400, f"Unknown LoRA: {', '.join(missing)}")
    job = _build_job(req)
    used = jobs.gpu_minutes_since(_today_start())
    if used + job.est_gpu_minutes > settings.daily_gpu_minutes_cap:
        raise HTTPException(
            429,
            f"Daily GPU cap reached ({used:.0f}/{settings.daily_gpu_minutes_cap} est. minutes). "
            "Raise DAILY_GPU_MINUTES_CAP if this is intended.",
        )
    jobs.put(job)
    queue.send(MODELS[job.model].queue, job.id)
    if launcher.enabled():
        threading.Thread(target=_wake_gpu, daemon=True).start()
    log.info("queued %s model=%s quality=%s est=%.1fmin", job.id, job.model, job.quality, job.est_gpu_minutes)
    return _view(job)


@app.get("/api/jobs", dependencies=[Depends(require_key)])
def list_jobs(limit: int = Query(40, ge=1, le=200), before: Optional[str] = None) -> list[JobView]:
    _, jobs, _ = get_backends()
    return [_view(j) for j in jobs.list(limit=limit, before=before)]


@app.get("/api/jobs/{job_id}", dependencies=[Depends(require_key)])
def get_job(job_id: str) -> JobView:
    _, jobs, _ = get_backends()
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return _view(job)


@app.post("/api/jobs/{job_id}/final", dependencies=[Depends(require_key)], status_code=201)
def render_final(job_id: str) -> JobView:
    """Approve a draft and re-render it at full quality with the same seed, prompt and settings."""
    _, jobs, _ = get_backends()
    draft = jobs.get(job_id)
    if not draft:
        raise HTTPException(404, "Job not found")
    if draft.status != "succeeded":
        raise HTTPException(409, "Only a finished draft can be approved")
    if draft.quality == "final":
        raise HTTPException(409, "This job is already a final render")
    draft.approved = True
    jobs.put(draft)
    req = JobCreate(
        **{
            **draft.model_dump(include=set(JobCreate.model_fields)),
            "quality": "final",
            "parent_job": draft.id,
        }
    )
    return create_job(req)


@app.post("/api/jobs/{job_id}/retry", dependencies=[Depends(require_key)], status_code=201)
def retry(job_id: str, new_seed: bool = False) -> JobView:
    _, jobs, _ = get_backends()
    old = jobs.get(job_id)
    if not old:
        raise HTTPException(404, "Job not found")
    data = old.model_dump(include=set(JobCreate.model_fields))
    if new_seed:
        data["seed"] = None
    data["parent_job"] = old.id
    return create_job(JobCreate(**data))


@app.post("/api/jobs/{job_id}/cancel", dependencies=[Depends(require_key)])
def cancel(job_id: str) -> JobView:
    _, jobs, _ = get_backends()
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.status == "queued":
        job.status = "cancelled"
        job.finished_at = utcnow()
        jobs.put(job)
    return _view(job)


@app.post("/api/jobs/{job_id}/use-as-input", dependencies=[Depends(require_key)])
def use_as_input(job_id: str) -> dict:
    """Turn a finished image into an upload asset, to animate it with image-to-video."""
    blobs, jobs, _ = get_backends()
    job = jobs.get(job_id)
    if not job or job.status != "succeeded" or job.is_video or not job.output_key:
        raise HTTPException(400, "Pick a finished image job")
    tmp = settings.data_dir / "tmp" / f"{job_id}.png"
    blobs.download_to(job.output_key, tmp)
    asset = new_id("a")
    blobs.put_file(f"uploads/{asset}.png", tmp, "image/png")
    tmp.unlink(missing_ok=True)
    return {"asset": asset, "url": blobs.url_for(f"uploads/{asset}.png")}


# ---------------------------------------------------------------- local files + web UI

if settings.storage_backend == "local":

    @app.get("/files/{key:path}")
    def local_file(key: str) -> FileResponse:
        # Local dev only. In Azure, media is served straight from Blob with SAS links.
        blobs, _, _ = get_backends()
        path = blobs.local_path(key)  # type: ignore[attr-defined]
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path)


WEB_DIST = Path(__file__).resolve().parent.parent / "web_dist"
if WEB_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        candidate = (WEB_DIST / full_path).resolve()
        if full_path and WEB_DIST.resolve() in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(WEB_DIST / "index.html")
