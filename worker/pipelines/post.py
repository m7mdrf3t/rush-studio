"""Post-processing with ffmpeg: audio mux, 2x upscale, frame interpolation, web encode, thumbnails.

These are the dependable baseline. docs/improvement-plan.md describes the model-based upgrades
(SeedVR2-class video upscaling, RIFE interpolation) that slot in here as phase 2.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from PIL import Image

log = logging.getLogger("studio.worker")


def _ffmpeg(*args: str) -> None:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args]
    log.debug("ffmpeg %s", " ".join(args))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr.strip()[-800:]}")


def finish_video(raw: Path, out: Path, audio: Optional[Path], upscale: int, interpolate_fps: Optional[int]) -> Path:
    filters: list[str] = []
    if interpolate_fps:
        filters.append(f"minterpolate=fps={interpolate_fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1")
    if upscale == 2:
        filters.append("scale=iw*2:ih*2:flags=lanczos")
        filters.append("unsharp=5:5:0.6:5:5:0.0")
    args = ["-i", str(raw)]
    if audio:
        args += ["-i", str(audio)]
    if filters:
        args += ["-vf", ",".join(filters)]
    args += ["-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if audio:
        args += ["-c:a", "aac", "-b:a", "192k", "-shortest"]
    else:
        args += ["-an"]
    args.append(str(out))
    _ffmpeg(*args)
    return out


def finish_image(raw: Path, out: Path, upscale: int) -> Path:
    if upscale == 2:
        img = Image.open(raw)
        img = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
        img.save(out)
    else:
        shutil.copyfile(raw, out)
    return out


def video_thumb(video: Path, out: Path) -> Path:
    _ffmpeg("-ss", "0.4", "-i", str(video), "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "4", str(out))
    return out


def image_thumb(image: Path, out: Path) -> Path:
    img = Image.open(image).convert("RGB")
    img.thumbnail((360, 640))
    img.save(out, "JPEG", quality=82)
    return out
