"""Job schema shared by the API and the GPU workers."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from .catalog import MODELS, PRESETS, Aspect, Kind, Quality

Status = Literal["queued", "running", "succeeded", "failed", "cancelled"]


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    # Sortable by time, then random: 20261221T035012-ab12cd34
    return f"{prefix}{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}-{secrets.token_hex(4)}"


class LoraRef(BaseModel):
    name: str = Field(..., pattern=r"^[A-Za-z0-9_.-]{1,80}$")
    scale: float = Field(1.0, ge=0.0, le=2.0)


class PostProcess(BaseModel):
    upscale: Literal[1, 2] = 1
    interpolate_fps: Optional[Literal[24, 30, 48, 60]] = None


class JobCreate(BaseModel):
    kind: Kind
    model: str
    prompt: str = Field(..., min_length=3, max_length=4000)
    negative_prompt: str = Field("", max_length=2000)
    preset: str = "none"
    quality: Quality = "draft"
    aspect: Aspect = "9:16"
    seconds: float = Field(5.0, ge=1.0, le=10.0)
    seed: Optional[int] = Field(None, ge=0, le=2**31 - 1)
    input_asset: Optional[str] = Field(None, description="Asset id from /api/uploads, needed for i2v and edit")
    loras: list[LoraRef] = Field(default_factory=list, max_length=4)
    post: PostProcess = Field(default_factory=PostProcess)
    parent_job: Optional[str] = None
    tags: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("model")
    @classmethod
    def _known_model(cls, v: str) -> str:
        if v not in MODELS:
            raise ValueError(f"unknown model '{v}'")
        return v

    @field_validator("preset")
    @classmethod
    def _known_preset(cls, v: str) -> str:
        if v not in PRESETS:
            raise ValueError(f"unknown preset '{v}'")
        return v

    @model_validator(mode="after")
    def _check_combo(self) -> "JobCreate":
        spec = MODELS[self.model]
        if self.kind not in spec.kinds:
            raise ValueError(f"model '{self.model}' does not support '{self.kind}'")
        if self.kind in ("i2v", "edit") and not self.input_asset:
            raise ValueError(f"'{self.kind}' needs an input image (input_asset)")
        if self.kind in ("t2i", "edit") and (self.post.interpolate_fps is not None):
            raise ValueError("frame interpolation only applies to video")
        return self


class Job(JobCreate):
    id: str
    status: Status = "queued"
    created_at: str = Field(default_factory=utcnow)
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    final_prompt: str = ""
    final_negative: str = ""
    width: int = 0
    height: int = 0
    frames: int = 0
    fps: int = 0
    steps: int = 0
    guidance: float = 0.0
    est_gpu_minutes: float = 0.0
    gpu_seconds: float = 0.0
    output_key: Optional[str] = None
    thumb_key: Optional[str] = None
    error: Optional[str] = None
    attempts: int = 0
    approved: bool = False

    @property
    def is_video(self) -> bool:
        return self.kind in ("t2v", "i2v")


class JobView(Job):
    est_cost_usd: float = 0.0
    cost_usd: Optional[float] = None
    output_url: Optional[str] = None
    thumb_url: Optional[str] = None
    input_url: Optional[str] = None


class QueueMessage(BaseModel):
    job_id: str
