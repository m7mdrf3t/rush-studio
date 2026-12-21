from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..schemas import Job


class BlobStore(ABC):
    @abstractmethod
    def put_file(self, key: str, path: Path, content_type: str) -> None: ...

    @abstractmethod
    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    def download_to(self, key: str, path: Path) -> Path: ...

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    @abstractmethod
    def url_for(self, key: str) -> str:
        """A URL the browser can open (signed and time-limited in Azure)."""


class JobStore(ABC):
    @abstractmethod
    def put(self, job: Job) -> None: ...

    @abstractmethod
    def get(self, job_id: str) -> Optional[Job]: ...

    @abstractmethod
    def list(self, limit: int = 50, before: Optional[str] = None) -> list[Job]:
        """Newest first. `before` is a job id for paging."""

    @abstractmethod
    def gpu_minutes_since(self, iso_ts: str) -> float:
        """Estimated GPU minutes of jobs created since a timestamp (for the daily cap)."""


@dataclass
class ReceivedMessage:
    queue: str
    job_id: str
    receipt: str
    dequeue_count: int
    message_id: str = ""


class JobQueue(ABC):
    @abstractmethod
    def send(self, queue: str, job_id: str) -> None: ...

    @abstractmethod
    def receive(self, queue: str, visibility_seconds: int) -> Optional[ReceivedMessage]: ...

    @abstractmethod
    def extend(self, msg: ReceivedMessage, visibility_seconds: int) -> ReceivedMessage:
        """Keep a long job invisible to other workers. Returns the message with its new receipt."""

    @abstractmethod
    def delete(self, msg: ReceivedMessage) -> None: ...

    @abstractmethod
    def depth(self, queue: str) -> int: ...
