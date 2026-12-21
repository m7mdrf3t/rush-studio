"""GPU worker: pulls jobs from its queues, runs the model, uploads results.

Runs as an Azure Container App on a serverless A100 that scales 0 -> 1 on queue length.
A job's queue message stays hidden while it runs (heartbeat), so a replica that dies
mid-render lets the job come back for one more try instead of being lost.
"""

from __future__ import annotations

import logging
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

from studio_common.catalog import MODELS
from studio_common.config import get_settings
from studio_common.schemas import Job, utcnow
from studio_common.storage import ReceivedMessage, get_backends

from pipelines import post

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("studio.worker")

VISIBILITY_SECONDS = 600
HEARTBEAT_SECONDS = 240
MAX_ATTEMPTS = 2

_stop = threading.Event()


def _handle_signal(signum, _frame):  # ACA sends SIGTERM on scale-in; finish the current job first.
    log.info("signal %s: finishing current job, then exiting", signum)
    _stop.set()


class Heartbeat(threading.Thread):
    def __init__(self, queue, msg: ReceivedMessage):
        super().__init__(daemon=True)
        self.queue, self.msg = queue, msg
        self.done = threading.Event()

    def run(self) -> None:
        while not self.done.wait(HEARTBEAT_SECONDS):
            try:
                self.msg = self.queue.extend(self.msg, VISIBILITY_SECONDS)
            except Exception as exc:  # noqa: BLE001
                log.warning("heartbeat failed: %s", exc)


def process(msg: ReceivedMessage, manager, settings) -> None:
    blobs, jobs, queue = get_backends()
    job = jobs.get(msg.job_id)
    if job is None or job.status in ("succeeded", "cancelled"):
        queue.delete(msg)
        return
    if msg.dequeue_count > MAX_ATTEMPTS:
        job.status, job.finished_at = "failed", utcnow()
        job.error = job.error or "Gave up after repeated worker restarts"
        jobs.put(job)
        queue.delete(msg)
        return

    job.status, job.started_at, job.attempts = "running", utcnow(), msg.dequeue_count
    job.error = None
    jobs.put(job)
    hb = Heartbeat(queue, msg)
    hb.start()
    workdir = Path(tempfile.mkdtemp(prefix=f"{job.id}-"))
    t0 = time.time()
    try:
        input_path = None
        if job.input_asset:
            input_path = blobs.download_to(f"uploads/{job.input_asset}.png", workdir / "input.png")

        if settings.mock_inference:
            from pipelines import mock

            result = mock.run(job, workdir)
        else:
            result = manager.run(job, input_path, workdir)

        if job.is_video:
            final = post.finish_video(result.path, workdir / "final.mp4", result.audio, job.post.upscale, job.post.interpolate_fps)
            thumb = post.video_thumb(final, workdir / "thumb.jpg")
            ext, ctype = "mp4", "video/mp4"
        else:
            final = post.finish_image(result.path, workdir / "final.png", job.post.upscale)
            thumb = post.image_thumb(final, workdir / "thumb.jpg")
            ext, ctype = "png", "image/png"

        day = job.created_at[:10]
        job.output_key = f"outputs/{day}/{job.id}.{ext}"
        job.thumb_key = f"thumbs/{day}/{job.id}.jpg"
        blobs.put_file(job.output_key, final, ctype)
        blobs.put_file(job.thumb_key, thumb, "image/jpeg")
        job.status = "succeeded"
    except Exception as exc:  # noqa: BLE001
        log.error("job %s failed: %s\n%s", job.id, exc, traceback.format_exc())
        job.error = f"{type(exc).__name__}: {exc}"[:1500]
        # Out-of-memory and bad inputs won't fix themselves on a retry; other errors get one more go.
        fatal = "out of memory" in str(exc).lower() or isinstance(exc, (ValueError, FileNotFoundError))
        job.status = "failed" if (fatal or msg.dequeue_count >= MAX_ATTEMPTS) else "queued"
    finally:
        hb.done.set()
        msg = hb.msg
        job.gpu_seconds = round(job.gpu_seconds + (time.time() - t0), 1)
        if job.status != "queued":
            job.finished_at = utcnow()
        jobs.put(job)
        if job.status in ("succeeded", "failed"):
            queue.delete(msg)
        shutil.rmtree(workdir, ignore_errors=True)
        log.info("job %s -> %s in %.0fs", job.id, job.status, time.time() - t0)


def main() -> int:
    settings = get_settings()
    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)
    _, _, queue = get_backends()
    queues = list(settings.worker_queues)
    unknown = set(queues) - {m.queue for m in MODELS.values()}
    if unknown:
        log.warning("queues with no models: %s", ", ".join(sorted(unknown)))

    manager = None
    if not settings.mock_inference:
        from pipelines.manager import PipelineManager

        manager = PipelineManager(settings.models_dir)

    log.info("worker up: queues=%s mock=%s", queues, settings.mock_inference)
    idle_since = time.time()
    backoff = 1.0
    while not _stop.is_set():
        got = False
        for q in queues:
            msg = queue.receive(q, VISIBILITY_SECONDS)
            if msg:
                got = True
                process(msg, manager, settings)
                idle_since, backoff = time.time(), 1.0
                break  # re-check from the first queue so one pool doesn't starve
        if got:
            continue
        if settings.exit_when_idle_seconds and time.time() - idle_since > settings.exit_when_idle_seconds:
            log.info("idle for %ss, exiting", settings.exit_when_idle_seconds)
            break
        _stop.wait(backoff)
        backoff = min(backoff * 1.5, 10.0)
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.exit(main())
