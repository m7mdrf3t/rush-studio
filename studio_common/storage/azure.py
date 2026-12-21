"""Azure backend: one Storage account with Blob (media), Queue (work) and Table (job history).

Auth is managed identity (DefaultAzureCredential). Browser links are user-delegation SAS URLs,
so no account key exists anywhere in the app. A connection string is accepted only for Azurite tests.
"""

from __future__ import annotations

import base64
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.data.tables import TableServiceClient, UpdateMode
from azure.storage.blob import BlobSasPermissions, BlobServiceClient, ContentSettings, generate_blob_sas
from azure.storage.queue import QueueServiceClient

from ..config import Settings
from ..schemas import Job
from .base import BlobStore, JobQueue, JobStore, ReceivedMessage

_PARTITION = "job"
# Table Storage caps a string property at 64 KB; the job body stays far below that.


def _credential():
    from azure.identity import DefaultAzureCredential

    return DefaultAzureCredential(exclude_interactive_browser_credential=True)


class AzureBlobStore(BlobStore):
    def __init__(self, s: Settings):
        self.s = s
        if s.storage_connection_string:
            self.svc = BlobServiceClient.from_connection_string(s.storage_connection_string)
        else:
            self.svc = BlobServiceClient(f"https://{s.storage_account}.blob.core.windows.net", credential=_credential())
        self.container = self.svc.get_container_client(s.media_container)
        try:
            self.container.create_container()
        except ResourceExistsError:
            pass
        self._udk = None
        self._udk_expiry: Optional[datetime] = None
        self._lock = threading.Lock()

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        with open(path, "rb") as fh:
            self.container.upload_blob(key, fh, overwrite=True, content_settings=ContentSettings(content_type=content_type),
                                       max_concurrency=4)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.container.upload_blob(key, data, overwrite=True, content_settings=ContentSettings(content_type=content_type))

    def download_to(self, key: str, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as fh:
            self.container.download_blob(key, max_concurrency=4).readinto(fh)
        return path

    def exists(self, key: str) -> bool:
        return self.container.get_blob_client(key).exists()

    def _delegation_key(self):
        now = datetime.now(timezone.utc)
        with self._lock:
            if self._udk is None or self._udk_expiry is None or self._udk_expiry - now < timedelta(hours=1):
                expiry = now + timedelta(hours=12)
                self._udk = self.svc.get_user_delegation_key(now - timedelta(minutes=5), expiry)
                self._udk_expiry = expiry
            return self._udk

    def url_for(self, key: str) -> str:
        now = datetime.now(timezone.utc)
        expiry = now + timedelta(minutes=self.s.sas_minutes)
        kwargs = dict(
            account_name=self.svc.account_name,
            container_name=self.s.media_container,
            blob_name=key,
            permission=BlobSasPermissions(read=True),
            expiry=expiry,
            start=now - timedelta(minutes=5),
        )
        if self.s.storage_connection_string:
            sas = generate_blob_sas(account_key=self.svc.credential.account_key, **kwargs)
        else:
            sas = generate_blob_sas(user_delegation_key=self._delegation_key(), **kwargs)
        return f"{self.container.get_blob_client(key).url}?{sas}"


class AzureJobStore(JobStore):
    def __init__(self, s: Settings):
        if s.storage_connection_string:
            svc = TableServiceClient.from_connection_string(s.storage_connection_string)
        else:
            svc = TableServiceClient(f"https://{s.storage_account}.table.core.windows.net", credential=_credential())
        self.table = svc.create_table_if_not_exists(s.jobs_table)

    @staticmethod
    def _row_key(job_id: str) -> str:
        # Table Storage sorts ascending by RowKey; invert the timestamp so newest comes first.
        return "".join(chr(ord("~") - (ord(ch) - ord("!"))) if "!" <= ch <= "~" else ch for ch in job_id)

    def put(self, job: Job) -> None:
        self.table.upsert_entity(
            {
                "PartitionKey": _PARTITION,
                "RowKey": self._row_key(job.id),
                "JobId": job.id,
                "CreatedAt": job.created_at,
                "Status": job.status,
                "EstGpuMinutes": float(job.est_gpu_minutes),
                "Body": job.model_dump_json(),
            },
            mode=UpdateMode.REPLACE,
        )

    def get(self, job_id: str) -> Optional[Job]:
        try:
            e = self.table.get_entity(_PARTITION, self._row_key(job_id))
        except ResourceNotFoundError:
            return None
        return Job.model_validate_json(e["Body"])

    def list(self, limit: int = 50, before: Optional[str] = None) -> list[Job]:
        flt = f"PartitionKey eq '{_PARTITION}'"
        if before:
            flt += f" and RowKey gt '{self._row_key(before)}'"
        out: list[Job] = []
        for e in self.table.query_entities(flt, results_per_page=limit, select=["Body"]):
            out.append(Job.model_validate_json(e["Body"]))
            if len(out) >= limit:
                break
        return out

    def gpu_minutes_since(self, iso_ts: str) -> float:
        flt = f"PartitionKey eq '{_PARTITION}' and CreatedAt ge '{iso_ts}'"
        return float(sum(e.get("EstGpuMinutes", 0.0) for e in self.table.query_entities(flt, select=["EstGpuMinutes"])))


class AzureJobQueue(JobQueue):
    def __init__(self, s: Settings):
        if s.storage_connection_string:
            self.svc = QueueServiceClient.from_connection_string(s.storage_connection_string)
        else:
            self.svc = QueueServiceClient(f"https://{s.storage_account}.queue.core.windows.net", credential=_credential())
        self._clients: dict = {}

    def _q(self, name: str):
        if name not in self._clients:
            q = self.svc.get_queue_client(name)
            try:
                q.create_queue()
            except ResourceExistsError:
                pass
            self._clients[name] = q
        return self._clients[name]

    def send(self, queue: str, job_id: str) -> None:
        # Base64 so the KEDA azure-queue scaler and the portal read it the same way.
        body = base64.b64encode(json.dumps({"job_id": job_id}).encode()).decode()
        self._q(queue).send_message(body)

    def receive(self, queue: str, visibility_seconds: int) -> Optional[ReceivedMessage]:
        msgs = self._q(queue).receive_messages(max_messages=1, visibility_timeout=visibility_seconds)
        for m in msgs:
            payload = json.loads(base64.b64decode(m.content))
            return ReceivedMessage(
                queue=queue, job_id=payload["job_id"], receipt=m.pop_receipt, dequeue_count=m.dequeue_count, message_id=m.id
            )
        return None

    def extend(self, msg: ReceivedMessage, visibility_seconds: int) -> ReceivedMessage:
        r = self._q(msg.queue).update_message(msg.message_id, msg.receipt, visibility_timeout=visibility_seconds)
        msg.receipt = r.pop_receipt
        return msg

    def delete(self, msg: ReceivedMessage) -> None:
        self._q(msg.queue).delete_message(msg.message_id, msg.receipt)

    def depth(self, queue: str) -> int:
        return int(self._q(queue).get_queue_properties().approximate_message_count or 0)
