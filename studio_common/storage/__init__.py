"""Storage backends.

Three small interfaces cover the whole platform:
  * BlobStore  - media files (uploads, outputs, thumbnails)
  * JobStore   - job records (history)
  * JobQueue   - work items for GPU workers, one queue per GPU pool
"""

from __future__ import annotations

from functools import lru_cache

from ..config import get_settings
from .base import BlobStore, JobQueue, JobStore, ReceivedMessage


@lru_cache(maxsize=1)
def get_backends() -> tuple[BlobStore, JobStore, JobQueue]:
    s = get_settings()
    if s.storage_backend == "azure":
        from .azure import AzureBlobStore, AzureJobQueue, AzureJobStore

        return AzureBlobStore(s), AzureJobStore(s), AzureJobQueue(s)
    if s.storage_backend == "local":
        from .local import LocalBlobStore, LocalJobQueue, LocalJobStore

        s.data_dir.mkdir(parents=True, exist_ok=True)
        return LocalBlobStore(s), LocalJobStore(s), LocalJobQueue(s)
    raise ValueError(f"Unknown STORAGE_BACKEND '{s.storage_backend}'")


__all__ = ["BlobStore", "JobStore", "JobQueue", "ReceivedMessage", "get_backends"]
