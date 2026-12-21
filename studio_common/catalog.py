"""Model catalog and RUSH presets.

Everything the UI shows and the worker runs comes from here, so adding a model is one entry.
Licences were checked in Dec 2026; re-check a model card before switching a model into production.

Resolution rules:
  * Wan 2.2 A14B: trained at 480p/720p, 16 fps, frames = 4k+1 (81 frames = 5 s).
  * Wan 2.2 TI2V-5B: 1280x704 / 704x1280, 24 fps, frames = 4k+1.
  * LTX-2.5: width/height divisible by 32, frames = 8k+1.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

Kind = Literal["t2v", "i2v", "t2i", "edit"]
Quality = Literal["draft", "final"]
Aspect = Literal["9:16", "16:9", "1:1"]


@dataclass(frozen=True)
class QualityProfile:
    sizes: dict[str, tuple[int, int]]  # aspect -> (width, height)
    steps: int
    guidance: float
    fps: int = 16
    max_seconds: float = 5.0
    # Rough GPU minutes per job on one A100 80GB, used for the daily cap and the UI estimate.
    est_gpu_minutes: float = 1.0
    extra: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ModelSpec:
    key: str
    label: str
    repo: str
    kinds: tuple[Kind, ...]
    queue: str
    licence: str
    commercial_ok: str
    draft: QualityProfile
    final: QualityProfile
    frame_rule: int = 4  # frames must be frame_rule*k + 1 (video only)
    audio: bool = False
    experimental: bool = False
    notes: str = ""
    # Optional speed LoRAs applied for drafts only (repo, weight file, scale).
    draft_loras: tuple[tuple[str, str, float], ...] = ()

    def profile(self, quality: Quality) -> QualityProfile:
        return self.final if quality == "final" else self.draft

    def public(self) -> dict:
        d = asdict(self)
        d.pop("draft_loras", None)
        return d


WAN_480 = {"9:16": (480, 832), "16:9": (832, 480), "1:1": (640, 640)}
WAN_720 = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (960, 960)}
WAN5B = {"9:16": (704, 1280), "16:9": (1280, 704), "1:1": (960, 960)}
LTX_DRAFT = {"9:16": (544, 960), "16:9": (960, 544), "1:1": (768, 768)}
LTX_FINAL = {"9:16": (1088, 1920), "16:9": (1920, 1088), "1:1": (1280, 1280)}
IMG_DRAFT = {"9:16": (768, 1344), "16:9": (1344, 768), "1:1": (1024, 1024)}
IMG_FINAL = {"9:16": (1088, 1920), "16:9": (1920, 1088), "1:1": (1536, 1536)}

MODELS: dict[str, ModelSpec] = {
    m.key: m
    for m in [
        ModelSpec(
            key="wan22-i2v-a14b",
            label="Wan 2.2 I2V 14B (أقوى جودة، من صورة)",
            repo="Wan-AI/Wan2.2-I2V-A14B-Diffusers",
            kinds=("i2v",),
            queue="gpu-video",
            licence="Apache-2.0",
            commercial_ok="yes",
            draft=QualityProfile(WAN_480, steps=4, guidance=1.0, fps=16, max_seconds=5, est_gpu_minutes=3,
                                 extra={"lightning": True}),
            final=QualityProfile(WAN_720, steps=40, guidance=3.5, fps=16, max_seconds=5, est_gpu_minutes=30),
            notes="Draft uses the lightx2v 4-step distill LoRAs (Apache-2.0); final uses the full 40-step schedule.",
            draft_loras=(
                ("lightx2v/Wan2.2-Distill-Loras", "high_noise", 1.0),
                ("lightx2v/Wan2.2-Distill-Loras", "low_noise", 1.0),
            ),
        ),
        ModelSpec(
            key="wan22-t2v-a14b",
            label="Wan 2.2 T2V 14B (أقوى جودة، من نص)",
            repo="Wan-AI/Wan2.2-T2V-A14B-Diffusers",
            kinds=("t2v",),
            queue="gpu-video",
            licence="Apache-2.0",
            commercial_ok="yes",
            draft=QualityProfile(WAN_480, steps=20, guidance=3.0, fps=16, max_seconds=5, est_gpu_minutes=8),
            final=QualityProfile(WAN_720, steps=40, guidance=4.0, fps=16, max_seconds=5, est_gpu_minutes=30),
        ),
        ModelSpec(
            key="wan22-ti2v-5b",
            label="Wan 2.2 5B (سريع، نص أو صورة)",
            repo="Wan-AI/Wan2.2-TI2V-5B-Diffusers",
            kinds=("t2v", "i2v"),
            queue="gpu-video",
            licence="Apache-2.0",
            commercial_ok="yes",
            draft=QualityProfile(WAN5B, steps=30, guidance=5.0, fps=24, max_seconds=5, est_gpu_minutes=4),
            final=QualityProfile(WAN5B, steps=50, guidance=5.0, fps=24, max_seconds=5, est_gpu_minutes=8),
        ),
        ModelSpec(
            key="ltx25",
            label="LTX-2.5 22B (فيديو بصوت، لحد 1080p)",
            repo="Lightricks/LTX-2.5-Diffusers",
            kinds=("t2v", "i2v"),
            queue="gpu-video",
            licence="LTX-2.x Community License",
            commercial_ok="free under $10M yearly revenue; paid licence above",
            draft=QualityProfile(LTX_DRAFT, steps=8, guidance=1.0, fps=24, max_seconds=6, est_gpu_minutes=3,
                                 extra={"distilled": True}),
            final=QualityProfile(LTX_FINAL, steps=40, guidance=4.0, fps=24, max_seconds=8, est_gpu_minutes=15),
            frame_rule=8,
            audio=True,
            experimental=True,
            notes="Diffusers support needs diffusers from GitHub main. Validate on first deploy before relying on it.",
        ),
        ModelSpec(
            key="zimage-turbo",
            label="Z-Image Turbo (صور سريعة جدًا)",
            repo="Tongyi-MAI/Z-Image-Turbo",
            kinds=("t2i",),
            queue="gpu-image",
            licence="Apache-2.0",
            commercial_ok="yes",
            draft=QualityProfile(IMG_DRAFT, steps=8, guidance=0.0, est_gpu_minutes=0.2),
            final=QualityProfile(IMG_FINAL, steps=9, guidance=0.0, est_gpu_minutes=0.4),
        ),
        ModelSpec(
            key="qwen-image-2512",
            label="Qwen-Image 2512 (صور بنص مكتوب جوّاها)",
            repo="Qwen/Qwen-Image-2512",
            kinds=("t2i",),
            queue="gpu-image",
            licence="Apache-2.0",
            commercial_ok="yes",
            draft=QualityProfile(IMG_DRAFT, steps=25, guidance=4.0, est_gpu_minutes=0.7),
            final=QualityProfile(IMG_FINAL, steps=50, guidance=4.0, est_gpu_minutes=2),
        ),
        ModelSpec(
            key="qwen-image-edit-2511",
            label="Qwen-Image Edit 2511 (تعديل صورة)",
            repo="Qwen/Qwen-Image-Edit-2511",
            kinds=("edit",),
            queue="gpu-image",
            licence="Apache-2.0",
            commercial_ok="yes",
            draft=QualityProfile(IMG_DRAFT, steps=25, guidance=4.0, est_gpu_minutes=0.7),
            final=QualityProfile(IMG_FINAL, steps=50, guidance=4.0, est_gpu_minutes=2),
        ),
    ]
}


@dataclass(frozen=True)
class Preset:
    key: str
    label: str
    kinds: tuple[Kind, ...]
    prefix: str
    suffix: str
    negative: str
    aspect: Aspect = "9:16"


RUSH_NEGATIVE = (
    "low quality, blurry, jpeg artifacts, distorted hands, extra fingers, deformed face, "
    "cheap interior, plastic look, oversaturated, watermark, logo, garbled text, static camera, "
    "frozen motion, flicker"
)

PRESETS: dict[str, Preset] = {
    p.key: p
    for p in [
        Preset(
            key="none",
            label="بدون (البرومبت زي ما هو)",
            kinds=("t2v", "i2v", "t2i", "edit"),
            prefix="",
            suffix="",
            negative="",
        ),
        Preset(
            key="rush-luxury-follow",
            label="RUSH: مكان راقي + كاميرا سريعة ورا الشخصية",
            kinds=("t2v", "i2v"),
            prefix="Cinematic vertical shot in an upscale, class A setting.",
            suffix=(
                "The character keeps moving; a fast, handheld tracking camera follows closely and reacts to the movement. "
                "Premium materials, warm practical lights, shallow depth of field, rich contrast, "
                "subtle yellow (#FFF500) accents against deep black tones, 4k commercial look."
            ),
            negative=RUSH_NEGATIVE,
        ),
        Preset(
            key="rush-market-broll",
            label="RUSH: لقطات بورصة وشاشات (من غير أشخاص)",
            kinds=("t2v", "i2v", "t2i"),
            prefix="Stylish financial b-roll, no people in focus.",
            suffix=(
                "Glowing market tickers and candlestick charts on dark glass screens, slow parallax and rack focus, "
                "black canvas with neon yellow (#FFF500) highlights, clean modern fintech mood."
            ),
            negative=RUSH_NEGATIVE + ", people in focus, readable fake numbers",
        ),
        Preset(
            key="rush-product-phone",
            label="RUSH: موبايل وتطبيق في مكان فخم",
            kinds=("t2v", "i2v", "t2i", "edit"),
            prefix="Premium product shot of a modern smartphone showing a fintech app.",
            suffix=(
                "Placed on a marble cafe table next to a fancy cup of matcha, soft morning light, "
                "black and yellow (#FFF500) brand palette, macro lens, slow orbit camera."
            ),
            negative=RUSH_NEGATIVE,
        ),
        Preset(
            key="rush-poster",
            label="RUSH: بوستر/كفر بوست",
            kinds=("t2i", "edit"),
            prefix="Bold social media poster, black background, neon yellow (#FFF500) accents.",
            suffix="Minimal layout with generous empty space for headline text, crisp, high contrast, editorial design.",
            negative=RUSH_NEGATIVE,
        ),
    ]
}


def models_for(kind: Kind) -> list[ModelSpec]:
    return [m for m in MODELS.values() if kind in m.kinds]


def snap_frames(seconds: float, fps: int, rule: int, max_seconds: float) -> int:
    """Frames for a clip length, snapped to rule*k + 1 and clamped to the model's max length."""
    seconds = max(1.0, min(seconds, max_seconds))
    k = max(1, round((seconds * fps - 1) / rule))
    return rule * k + 1


def apply_preset(preset_key: str, prompt: str, negative: str) -> tuple[str, str]:
    preset = PRESETS.get(preset_key) or PRESETS["none"]
    full = " ".join(s for s in (preset.prefix, prompt.strip(), preset.suffix) if s)
    neg = ", ".join(s for s in (preset.negative, negative.strip()) if s)
    return full, neg
