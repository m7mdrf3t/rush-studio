"""Loads one model at a time onto the GPU and runs jobs on it.

Model weights come from the Hugging Face cache on the shared Azure Files mount (HF_HOME=/models/hf),
filled once by the model-sync job, so a cold GPU replica never downloads 100+ GB from the internet.
"""

from __future__ import annotations

import gc
import logging
import time
from pathlib import Path
from typing import Any, Optional

from PIL import Image

from studio_common.catalog import MODELS, ModelSpec
from studio_common.schemas import Job

from .common import apply_user_loras, call_pipe, cover_resize, place

log = logging.getLogger("studio.worker")


class Output:
    def __init__(self, path: Path, content_type: str, audio: Optional[Path] = None):
        self.path = path
        self.content_type = content_type
        self.audio = audio


class PipelineManager:
    def __init__(self, models_dir: Path):
        self.models_dir = models_dir
        self.key: Optional[str] = None
        self.pipe: Any = None
        self.speed_adapters: list[str] = []

    # ------------------------------------------------------------ loading

    def _unload(self) -> None:
        if self.pipe is None:
            return
        import torch

        log.info("unloading %s", self.key)
        self.pipe = None
        self.key = None
        self.speed_adapters = []
        gc.collect()
        torch.cuda.empty_cache()

    def get(self, spec: ModelSpec) -> Any:
        if self.key == spec.key:
            return self.pipe
        self._unload()
        import torch
        from diffusers import DiffusionPipeline

        t0 = time.time()
        log.info("loading %s from %s", spec.key, spec.repo)
        pipe = DiffusionPipeline.from_pretrained(spec.repo, torch_dtype=torch.bfloat16)
        big = spec.key in ("wan22-i2v-a14b", "wan22-t2v-a14b", "ltx25")
        place(pipe, "model" if big else "none")
        self.pipe, self.key = pipe, spec.key
        log.info("loaded %s in %.0fs", spec.key, time.time() - t0)
        return pipe

    def _speed_loras(self, spec: ModelSpec, enable: bool) -> list[str]:
        """Load (once) the 4-step distill LoRAs used for drafts; returns adapter names to activate."""
        if not spec.draft_loras or not enable:
            return []
        if not self.speed_adapters:
            kind = "i2v" if "i2v" in spec.key else "t2v"
            local_dir = self.models_dir / "speed-loras"  # filled by scripts/sync_models.py
            local = sorted(p.name for p in local_dir.glob("*.safetensors")) if local_dir.is_dir() else []
            for repo_id, which, _scale in spec.draft_loras:
                matches = [f for f in local if kind in f.lower() and which in f.lower()]
                adapter = f"speed_{which}"
                extra = {"load_into_transformer_2": True} if which == "low_noise" else {}
                if matches:
                    log.info("loading speed LoRA %s", matches[-1])
                    self.pipe.load_lora_weights(str(local_dir / matches[-1]), adapter_name=adapter, **extra)
                else:
                    from huggingface_hub import list_repo_files

                    files = sorted(f for f in list_repo_files(repo_id) if f.endswith(".safetensors"))
                    remote = [f for f in files if kind in f.lower() and which in f.lower()]
                    if not remote:
                        raise RuntimeError(f"No {kind} {which} distill LoRA found in {repo_id}")
                    log.info("loading speed LoRA %s/%s", repo_id, remote[-1])
                    self.pipe.load_lora_weights(repo_id, weight_name=remote[-1], adapter_name=adapter, **extra)
                self.speed_adapters.append(adapter)
        return list(self.speed_adapters)

    # ------------------------------------------------------------ running

    def run(self, job: Job, input_image: Optional[Path], workdir: Path) -> Output:
        import torch
        from diffusers.utils import export_to_video

        spec = MODELS[job.model]
        pipe = self.get(spec)
        generator = torch.Generator(device="cuda").manual_seed(int(job.seed or 0))
        two_experts = spec.key in ("wan22-i2v-a14b", "wan22-t2v-a14b")

        # Adapters: speed LoRAs for drafts + the job's own brand/character LoRAs.
        lightning = job.quality == "draft" and bool(spec.draft.extra.get("lightning"))
        names = self._speed_loras(spec, lightning)
        scales = [1.0] * len(names)
        u_names, u_scales = apply_user_loras(pipe, job.loras, self.models_dir, two_experts)
        names += u_names
        scales += u_scales
        if hasattr(pipe, "set_adapters"):
            if names:
                pipe.set_adapters(names, adapter_weights=scales)
            elif hasattr(pipe, "disable_lora") and getattr(pipe, "get_list_adapters", lambda: {})():
                pipe.disable_lora()
        if names and hasattr(pipe, "enable_lora"):
            pipe.enable_lora()

        image = None
        if input_image is not None:
            image = cover_resize(Image.open(input_image), job.width, job.height)

        common = dict(
            prompt=job.final_prompt,
            height=job.height,
            width=job.width,
            num_inference_steps=job.steps,
            generator=generator,
        )

        if job.kind in ("t2v", "i2v"):
            kwargs = dict(common, negative_prompt=job.final_negative or None, num_frames=job.frames,
                          guidance_scale=job.guidance, image=image)
            if two_experts:
                # Wan 2.2 MoE: the low-noise expert usually wants a little less guidance.
                kwargs["guidance_scale_2"] = 1.0 if lightning else max(1.0, job.guidance - 0.5)
            if spec.key == "ltx25":
                kwargs["frame_rate"] = job.fps
            result = call_pipe(pipe, **kwargs)
            frames = result.frames[0]
            out = workdir / "raw.mp4"
            export_to_video(frames, str(out), fps=job.fps)
            audio_path = None
            audio = getattr(result, "audio", None)
            if audio is not None:
                audio_path = _save_audio(audio, workdir / "audio.wav")
            return Output(out, "video/mp4", audio_path)

        # Images
        kwargs = dict(common)
        if spec.key == "zimage-turbo":
            kwargs["guidance_scale"] = 0.0  # Turbo is distilled; CFG off.
        else:
            kwargs["negative_prompt"] = job.final_negative or " "
            kwargs["true_cfg_scale"] = job.guidance
            kwargs["guidance_scale"] = job.guidance
        if job.kind == "edit":
            kwargs["image"] = [image] if image is not None else None
        result = call_pipe(pipe, **kwargs)
        img = result.images[0]
        out = workdir / "out.png"
        img.save(out)
        return Output(out, "image/png")


def _save_audio(audio: Any, path: Path) -> Optional[Path]:
    """Best-effort save of a pipeline's audio track (LTX-2.x returns a waveform tensor)."""
    try:
        import numpy as np
        import soundfile as sf

        arr = audio[0] if isinstance(audio, (list, tuple)) else audio
        if hasattr(arr, "detach"):
            arr = arr.detach().float().cpu().numpy()
        arr = np.asarray(arr).squeeze()
        if arr.ndim == 2 and arr.shape[0] in (1, 2):
            arr = arr.T
        sf.write(str(path), arr, 48000)
        return path
    except Exception as exc:  # noqa: BLE001
        log.warning("could not save audio track: %s", exc)
        return None
