"""Runtime settings, read from environment variables.

STORAGE_BACKEND=local  -> files + SQLite under DATA_DIR (dev, tests, single box)
STORAGE_BACKEND=azure  -> Blob + Queue + Table in one Storage account (production)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    storage_backend: str = field(default_factory=lambda: os.getenv("STORAGE_BACKEND", "local"))
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", "./.studio-data")).resolve())

    # Azure (used when storage_backend == "azure")
    storage_account: str = field(default_factory=lambda: os.getenv("AZURE_STORAGE_ACCOUNT", ""))
    # Optional: only for local Azurite testing. In Azure, managed identity is used.
    storage_connection_string: str = field(default_factory=lambda: os.getenv("AZURE_STORAGE_CONNECTION_STRING", ""))
    media_container: str = field(default_factory=lambda: os.getenv("MEDIA_CONTAINER", "media"))
    jobs_table: str = field(default_factory=lambda: os.getenv("JOBS_TABLE", "jobs"))
    sas_minutes: int = field(default_factory=lambda: int(os.getenv("SAS_MINUTES", "240")))

    # Shared models folder (Azure Files mount in production)
    models_dir: Path = field(default_factory=lambda: Path(os.getenv("MODELS_DIR", "/models")))

    # API
    api_key: str = field(default_factory=lambda: os.getenv("STUDIO_API_KEY", ""))
    public_base_url: str = field(default_factory=lambda: os.getenv("PUBLIC_BASE_URL", ""))
    max_upload_mb: int = field(default_factory=lambda: int(os.getenv("MAX_UPLOAD_MB", "25")))
    # Hard cap on estimated GPU minutes per UTC day, so a runaway script can't burn the budget.
    daily_gpu_minutes_cap: int = field(default_factory=lambda: int(os.getenv("DAILY_GPU_MINUTES_CAP", "240")))
    # Used only to show estimated cost in the UI (spot A100 by default).
    gpu_hourly_usd: float = field(default_factory=lambda: float(os.getenv("GPU_HOURLY_USD", "0.75")))

    # Worker
    worker_queues: tuple[str, ...] = field(
        default_factory=lambda: tuple(q.strip() for q in os.getenv("WORKER_QUEUES", "gpu-video,gpu-image").split(",") if q.strip())
    )
    mock_inference: bool = field(default_factory=lambda: _bool("MOCK_INFERENCE", False))
    hf_token: str = field(default_factory=lambda: os.getenv("HF_TOKEN", ""))
    exit_when_idle_seconds: int = field(default_factory=lambda: int(os.getenv("EXIT_WHEN_IDLE_SECONDS", "0")))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
