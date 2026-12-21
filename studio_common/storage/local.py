"""Local backend: files on disk + SQLite for jobs and queues. For dev, tests and a single GPU box."""

from __future__ import annotations

import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from ..config import Settings
from ..schemas import Job
from .base import BlobStore, JobQueue, JobStore, ReceivedMessage

_LOCK = threading.Lock()


def _safe_key(key: str) -> str:
    parts = [p for p in key.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    if not parts:
        raise ValueError("empty key")
    return "/".join(parts)


class _Db:
    def __init__(self, path: Path):
        self.path = path
        with self.conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute(
                "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, created_at TEXT, est REAL, body TEXT NOT NULL)"
            )
            c.execute(
                "CREATE TABLE IF NOT EXISTS queue (id TEXT PRIMARY KEY, queue TEXT, job_id TEXT, "
                "visible_at REAL, receipt TEXT, dequeue_count INTEGER DEFAULT 0, inserted REAL)"
            )
            c.execute("CREATE INDEX IF NOT EXISTS q_idx ON queue(queue, visible_at)")

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            yield c
        finally:
            c.close()


class LocalBlobStore(BlobStore):
    def __init__(self, s: Settings):
        self.root = s.data_dir / "blobs"
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / _safe_key(key)).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("bad key")
        return p

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        dst = self._path(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dst)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        dst = self._path(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)

    def download_to(self, key: str, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self._path(key), path)
        return path

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def url_for(self, key: str) -> str:
        return f"/files/{_safe_key(key)}"

    def local_path(self, key: str) -> Path:
        return self._path(key)


class LocalJobStore(JobStore):
    def __init__(self, s: Settings):
        self.db = _Db(s.data_dir / "studio.sqlite")

    def put(self, job: Job) -> None:
        with _LOCK, self.db.conn() as c:
            c.execute(
                "INSERT INTO jobs(id, created_at, est, body) VALUES(?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET body=excluded.body, est=excluded.est",
                (job.id, job.created_at, job.est_gpu_minutes, job.model_dump_json()),
            )

    def get(self, job_id: str) -> Optional[Job]:
        with self.db.conn() as c:
            row = c.execute("SELECT body FROM jobs WHERE id=?", (job_id,)).fetchone()
        return Job.model_validate_json(row[0]) if row else None

    def list(self, limit: int = 50, before: Optional[str] = None) -> list[Job]:
        with self.db.conn() as c:
            if before:
                rows = c.execute(
                    "SELECT body FROM jobs WHERE id < ? ORDER BY id DESC LIMIT ?", (before, limit)
                ).fetchall()
            else:
                rows = c.execute("SELECT body FROM jobs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [Job.model_validate_json(r[0]) for r in rows]

    def gpu_minutes_since(self, iso_ts: str) -> float:
        with self.db.conn() as c:
            row = c.execute("SELECT COALESCE(SUM(est),0) FROM jobs WHERE created_at >= ?", (iso_ts,)).fetchone()
        return float(row[0] or 0)


class LocalJobQueue(JobQueue):
    def __init__(self, s: Settings):
        self.db = _Db(s.data_dir / "studio.sqlite")

    def send(self, queue: str, job_id: str) -> None:
        now = time.time()
        with _LOCK, self.db.conn() as c:
            c.execute(
                "INSERT INTO queue(id, queue, job_id, visible_at, receipt, inserted) VALUES(?,?,?,?,?,?)",
                (uuid.uuid4().hex, queue, job_id, now, "", now),
            )

    def receive(self, queue: str, visibility_seconds: int) -> Optional[ReceivedMessage]:
        now = time.time()
        with _LOCK, self.db.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute(
                "SELECT id, job_id, dequeue_count FROM queue WHERE queue=? AND visible_at<=? "
                "ORDER BY inserted LIMIT 1",
                (queue, now),
            ).fetchone()
            if not row:
                c.execute("COMMIT")
                return None
            receipt = uuid.uuid4().hex
            c.execute(
                "UPDATE queue SET visible_at=?, receipt=?, dequeue_count=dequeue_count+1 WHERE id=?",
                (now + visibility_seconds, receipt, row[0]),
            )
            c.execute("COMMIT")
        return ReceivedMessage(queue=queue, job_id=row[1], receipt=receipt, dequeue_count=row[2] + 1, message_id=row[0])

    def extend(self, msg: ReceivedMessage, visibility_seconds: int) -> ReceivedMessage:
        receipt = uuid.uuid4().hex
        with _LOCK, self.db.conn() as c:
            c.execute(
                "UPDATE queue SET visible_at=?, receipt=? WHERE id=? AND receipt=?",
                (time.time() + visibility_seconds, receipt, msg.message_id, msg.receipt),
            )
        msg.receipt = receipt
        return msg

    def delete(self, msg: ReceivedMessage) -> None:
        with _LOCK, self.db.conn() as c:
            c.execute("DELETE FROM queue WHERE id=?", (msg.message_id,))

    def depth(self, queue: str) -> int:
        with self.db.conn() as c:
            return int(c.execute("SELECT COUNT(*) FROM queue WHERE queue=?", (queue,)).fetchone()[0])
