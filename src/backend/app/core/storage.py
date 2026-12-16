"""通用 MinIO 对象存储工具。

对象按内容寻址（sha256）存储，天然支持秒传与跨业务去重：
- 同一内容只落一个 blob，上传时先 stat，命中即直接复用；
- 删除不直接删共享 blob，由 storage_gc 扫描 DB 引用后统一回收；
- 公开图片（头像 / 题面插图 / 站点 Logo）与私有数据（测试点 / SPJ）分域。
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import socket
from dataclasses import dataclass
from io import BytesIO
from typing import Any
from urllib.parse import urlsplit

from app.settings.config import get_settings

try:
    from minio.error import S3Error
except ModuleNotFoundError:  # 测试 / 最小 API 环境不要求安装 MinIO SDK
    S3Error = OSError

logger = logging.getLogger(__name__)

_BLOB_PREFIX = "blobs"
_PUBLIC = "public"
_PRIVATE = "private"
_PUBLIC_FILE_PREFIX = f"{_BLOB_PREFIX}/{_PUBLIC}/"


@dataclass(frozen=True)
class StoredObject:
    object_key: str
    content_type: str
    size: int


def _realm_of(object_key: str) -> str:
    """私有数据（测试点 / SPJ）与公开图片分域，公开桶不得读取私有 blob。"""
    if object_key.startswith("inbox/"):
        return "inbox"
    return _PRIVATE if object_key.startswith("problems/") else _PUBLIC


def normalize_key(object_key: str) -> str:
    """归一化对象 key：允许传 API URL / 裸 key。"""
    if object_key.startswith("/api/v1/files/"):
        object_key = object_key[len("/api/v1/files/") :]
    elif object_key.startswith(("http://", "https://")):
        object_key = urlsplit(object_key).path
        if object_key.startswith("/api/v1/files/"):
            object_key = object_key[len("/api/v1/files/") :]
    return object_key.strip("/")


class MinioStorage:
    """仅由服务端使用的 MinIO 适配器；不签发测试点公开 URL。"""

    def __init__(self) -> None:
        try:
            from minio import Minio
        except ModuleNotFoundError as exc:
            raise OSError("MinIO SDK is not installed") from exc
        settings = get_settings()
        self.bucket = settings.minio_bucket
        self.endpoint = settings.minio_endpoint
        self.secure = settings.minio_secure
        self._bucket_ready = False
        self.client: Any = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )

    def _ensure_bucket(self) -> None:
        """桶存在性只探查一次（进程内缓存）。"""
        if self._bucket_ready:
            return
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)
        self._bucket_ready = True

    async def ensure_ready(self) -> None:
        """Preflight object storage with a short TCP probe and bucket check."""
        await asyncio.to_thread(self._ensure_ready)

    def _ensure_ready(self) -> None:
        endpoint = self.endpoint
        parsed = urlsplit(endpoint if "://" in endpoint else f"//{endpoint}")
        host = parsed.hostname or "localhost"
        port = parsed.port or (443 if self.secure else 9000)
        try:
            with socket.create_connection((host, port), timeout=2):
                pass
        except OSError as exc:
            raise OSError("对象存储不可用（MinIO 未启动或地址不可达）") from exc
        try:
            self._ensure_bucket()
        except Exception as exc:
            raise OSError("对象存储不可用（无法访问桶）") from exc

    async def put_bytes(
        self, object_key: str, content: bytes, content_type: str
    ) -> StoredObject:
        return await asyncio.to_thread(
            self._put_bytes, object_key, content, content_type
        )

    def _put_bytes(
        self, object_key: str, content: bytes, content_type: str
    ) -> StoredObject:
        self._ensure_bucket()
        digest = hashlib.sha256(content).hexdigest()
        key = f"{_BLOB_PREFIX}/{_realm_of(object_key)}/{digest}"
        try:
            stat = self.client.stat_object(self.bucket, key)
        except S3Error as exc:
            if exc.code not in ("NoSuchKey", "NoSuchObject", "NoSuchBucket"):
                raise
            stat = None
        if stat is not None:
            return StoredObject(key, stat.content_type or content_type, stat.size)
        self.client.put_object(
            self.bucket,
            key,
            BytesIO(content),
            len(content),
            content_type=content_type,
        )
        return StoredObject(key, content_type, len(content))

    async def put_derived(
        self, object_key: str, content: bytes, content_type: str
    ) -> StoredObject:
        return await asyncio.to_thread(
            self._put_derived, object_key, content, content_type
        )

    def _put_derived(
        self, object_key: str, content: bytes, content_type: str
    ) -> StoredObject:
        """派生对象（缩略图）保持固定 key，不做内容寻址；随原图引用一起被 GC。"""
        self._ensure_bucket()
        key = normalize_key(object_key)
        self.client.put_object(
            self.bucket,
            key,
            BytesIO(content),
            len(content),
            content_type=content_type,
        )
        return StoredObject(key, content_type, len(content))

    async def get_bytes(self, object_key: str) -> tuple[bytes, str]:
        return await asyncio.to_thread(self._get_bytes, object_key)

    def _get_bytes(self, object_key: str) -> tuple[bytes, str]:
        key = normalize_key(object_key)
        response = self.client.get_object(self.bucket, key)
        try:
            return response.read(), response.headers.get(
                "Content-Type", "application/octet-stream"
            )
        finally:
            response.close()
            response.release_conn()

    async def iter_object(self, object_key: str, chunk_size: int = 1024 * 1024):
        """按块读取对象；用于大对象下发，峰值内存约一个 chunk。"""
        key = normalize_key(object_key)
        response = await asyncio.to_thread(self.client.get_object, self.bucket, key)
        try:
            while True:
                chunk = await asyncio.to_thread(response.read, chunk_size)
                if not chunk:
                    break
                yield chunk
        finally:
            response.close()
            response.release_conn()

    async def delete(self, object_key: str) -> None:
        """删除旧对象：内容寻址 blob 不直删，交给 storage_gc 统一回收。"""
        key = normalize_key(object_key)
        if key.startswith(f"{_BLOB_PREFIX}/"):
            return
        await asyncio.to_thread(self.client.remove_object, self.bucket, key)


_storage: MinioStorage | None = None


def get_storage() -> MinioStorage:
    global _storage
    if _storage is None:
        _storage = MinioStorage()
    return _storage


__all__ = [
    "MinioStorage",
    "S3Error",
    "StoredObject",
    "get_storage",
    "normalize_key",
    "_PUBLIC_FILE_PREFIX",
]