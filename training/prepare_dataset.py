"""Turn a folder of RUSH videos and images into a LoRA training dataset.

  python training/prepare_dataset.py SRC_DIR OUT_DIR --trigger rushstyle --mode video
  python training/prepare_dataset.py SRC_DIR OUT_DIR --trigger rushmo --mode image

video mode: cuts every video into clips of --seconds (default 3 s) at 16 fps, scaled so the short
            side is --short-side (default 480), which matches Wan 2.2 training.
image mode: copies images (and one frame every few seconds from videos), short side --short-side
            (default 1024), for character/identity LoRAs on Z-Image or Wan stills.

Each sample gets a .txt caption that starts with the trigger word. Captions are the part that
matters most: open captions.csv, describe what is in each sample in plain English (who, action,
place, camera move), and run with --apply-captions to write them back.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

VIDEO = {".mp4", ".mov", ".m4v", ".webm", ".mkv"}
IMAGE = {".png", ".jpg", ".jpeg", ".webp"}


def ffprobe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out or 0)


def cut_clips(src: Path, out: Path, seconds: float, short_side: int, stem: str) -> list[Path]:
    dur = ffprobe_duration(src)
    clips = []
    t, i = 0.0, 0
    scale = f"scale='if(lt(iw,ih),{short_side},-2)':'if(lt(iw,ih),-2,{short_side})'"
    while t + seconds <= dur + 0.01:
        dst = out / f"{stem}_{i:03d}.mp4"
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-t", f"{seconds:.2f}",
             "-i", str(src), "-vf", f"{scale},fps=16", "-an", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
             str(dst)],
            check=True,
        )
        clips.append(dst)
        t += seconds
        i += 1
    return clips


def frames_from_video(src: Path, out: Path, every: float, short_side: int, stem: str) -> list[Path]:
    pattern = out / f"{stem}_%03d.png"
    scale = f"scale='if(lt(iw,ih),{short_side},-2)':'if(lt(iw,ih),-2,{short_side})'"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vf", f"fps=1/{every},{scale}",
         str(pattern)],
        check=True,
    )
    return sorted(out.glob(f"{stem}_*.png"))


def resize_image(src: Path, dst: Path, short_side: int) -> Path:
    img = Image.open(src).convert("RGB")
    s = short_side / min(img.size)
    if s < 1:
        img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    img.save(dst.with_suffix(".png"))
    return dst.with_suffix(".png")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--trigger", required=True, help="unique token, e.g. rushstyle or rushmo")
    ap.add_argument("--mode", choices=["video", "image"], default="video")
    ap.add_argument("--seconds", type=float, default=3.0)
    ap.add_argument("--every", type=float, default=2.0, help="image mode: seconds between frames taken from videos")
    ap.add_argument("--short-side", type=int, default=0)
    ap.add_argument("--apply-captions", action="store_true", help="write captions.csv back into .txt files")
    args = ap.parse_args()

    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    sheet = out / "captions.csv"

    if args.apply_captions:
        with sheet.open(encoding="utf-8") as fh:
            n = 0
            for row in csv.DictReader(fh):
                cap = row["caption"].strip()
                if not cap:
                    continue
                if not cap.lower().startswith(args.trigger.lower()):
                    cap = f"{args.trigger}, {cap}"
                (out / row["file"]).with_suffix(".txt").write_text(cap, encoding="utf-8")
                n += 1
        print(f"wrote {n} captions")
        return 0

    short = args.short_side or (480 if args.mode == "video" else 1024)
    samples: list[Path] = []
    for f in sorted(p for p in args.src.rglob("*") if p.is_file()):
        ext = f.suffix.lower()
        stem = f.stem.replace(" ", "_")[:40]
        if ext in VIDEO and args.mode == "video":
            samples += cut_clips(f, out, args.seconds, short, stem)
        elif ext in VIDEO and args.mode == "image":
            samples += frames_from_video(f, out, args.every, short, stem)
        elif ext in IMAGE:
            samples.append(resize_image(f, out / stem, short))

    with sheet.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "caption"])
        for s in samples:
            default = f"{args.trigger}, "
            s.with_suffix(".txt").write_text(default, encoding="utf-8")
            w.writerow([s.name, default])
    print(f"{len(samples)} samples in {out}. Fill in {sheet.name}, then run again with --apply-captions.")
    if args.mode == "video" and len(samples) < 15:
        print("Tip: 20-60 clips give a much steadier style LoRA than a handful.", file=sys.stderr)
    if args.mode == "image" and len(samples) < 15:
        print("Tip: a character LoRA wants 20-40 varied photos: angles, outfits, light, distance.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is required")
    sys.exit(main())
