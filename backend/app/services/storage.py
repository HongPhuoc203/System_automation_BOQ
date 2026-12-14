from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from minio import Minio

from app.core.config import settings


class MinioStorageService:
    """S3-compatible object storage service backed by MinIO."""

    def __init__(self) -> None:
        self.client = Minio(
            settings.MINIO_ENDPOINT,
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_USE_SSL,
        )
        self.bucket = settings.MINIO_BUCKET_NAME

    def ensure_bucket(self) -> None:
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)

    def upload_bytes(
        self, object_key: str, data: bytes, content_type: str = "application/octet-stream"
    ) -> str:
        self.ensure_bucket()
        self.client.put_object(
            bucket_name=self.bucket,
            object_name=object_key,
            data=io.BytesIO(data),
            length=len(data),
            content_type=content_type,
        )
        return object_key

    def upload_json(self, object_key: str, payload: dict[str, Any]) -> str:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return self.upload_bytes(object_key, raw, content_type="application/json")

    def upload_file(
        self, object_key: str, file_path: str | Path, content_type: str = "application/octet-stream"
    ) -> str:
        self.ensure_bucket()
        self.client.fput_object(
            bucket_name=self.bucket,
            object_name=object_key,
            file_path=str(file_path),
            content_type=content_type,
        )
        return object_key

    def download_to_file(self, object_key: str, destination: str | Path) -> Path:
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.client.fget_object(self.bucket, object_key, str(dest))
        return dest

    def get_bytes(self, object_key: str) -> bytes:
        response = self.client.get_object(self.bucket, object_key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()


storage_service = MinioStorageService()
