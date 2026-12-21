"""MOCK_INFERENCE=1: produces a labelled test pattern instead of running a model.

Used for local development, CI and the first Azure smoke test, so the whole path
(API -> queue -> worker -> storage -> UI) can be checked without paying for a GPU.
It never calls any AI model.
"""

from __future__ import annotations

import subprocess
import textwrap
import time
from pathlib import Path

from PIL import Image, ImageDraw

from studio_common.schemas import Job

from .manager import Output


def run(job: Job, workdir: Path) -> Output:
    time.sleep(1.0)
    label = f"MOCK {job.model} {job.quality} {job.width}x{job.height} seed {job.seed}"
    if job.kind in ("t2v", "i2v"):
        out = workdir / "raw.mp4"
        seconds = max(1.0, job.frames / max(job.fps, 1))
        safe = label.replace(":", " ").replace("'", "")
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", f"testsrc2=size={job.width}x{job.height}:rate={job.fps}:duration={seconds:.2f}",
                "-vf", f"drawbox=x=0:y=0:w=iw:h=70:color=black@0.8:t=fill,"
                       f"drawtext=text='{safe}':x=16:y=24:fontsize=20:fontcolor=0xFFF500",
                "-pix_fmt", "yuv420p", str(out),
            ],
            check=True,
        )
        return Output(out, "video/mp4")
    img = Image.new("RGB", (job.width, job.height), (0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, job.width, 90], fill=(255, 245, 0))
    d.text((20, 30), label, fill=(0, 0, 0))
    y = 130
    for line in textwrap.wrap(job.final_prompt, 60)[:20]:
        d.text((20, y), line, fill=(255, 255, 255))
        y += 22
    out = workdir / "out.png"
    img.save(out)
    return Output(out, "image/png")
