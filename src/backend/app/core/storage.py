"""通用 S3 对象存储工具。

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
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from threading import Lock
from urllib.parse import unquote, urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.settings.config import get_settings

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


@dataclass(frozen=True)
class ObjectMetadata:
    object_key: str
    size: int
    last_modified: datetime


def _realm_of(object_key: str) -> str:
    """私有数据（测试点 / SPJ）与公开图片分域，公开桶不得读取私有 blob。"""
    if object_key.startswith("inbox/"):
        return "inbox"
    return _PRIVATE if object_key.startswith("problems/") else _PUBLIC


def normalize_key(object_key: str) -> str:
    """归一化对象 key：允许传 API URL / 裸 key。"""
    if object_key.startswith(("/api/v1/files/", "http://", "https://")):
        # API URLs may carry thumbnail query parameters or fragments; store the
        # decoded path, not those presentation parameters.
        object_key = unquote(urlsplit(object_key).path)
        if object_key.startswith("/api/v1/files/"):
            object_key = object_key[len("/api/v1/files/") :]
    return object_key.strip("/")


@contextmanager
def _s3_errors():
    """业务层只处理 I/O 异常，不依赖 SDK 的异常类型和响应结构。"""
    try:
        yield
    except ClientError as exc:
        raise OSError(f"S3 {exc.operation_name}: {exc.response['Error']['Code']}") from exc
    except BotoCoreError as exc:
        raise OSError("S3 请求失败") from exc


class S3Storage:
    """仅由服务端使用的 S3 适配器；不签发测试点公开 URL。"""

    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.s3_bucket
        self._address = settings.s3_address
        self._region = settings.s3_region
        self._auto_create = settings.s3_auto_create_bucket
        self._bucket_ready = False
        self._bucket_lock = Lock()
        with _s3_errors():
            self._client = boto3.session.Session().client(
                "s3",
                endpoint_url=settings.s3_url,
                aws_access_key_id=settings.s3_access_key,
                aws_secret_access_key=settings.s3_secret_key,
                region_name=self._region,
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": settings.s3_addressing_style},
                    connect_timeout=3,
                    read_timeout=30,
                    retries={"mode": "standard", "total_max_attempts": 3},
                ),
            )

    def _ensure_bucket(self) -> None:
        """只在桶确实不存在且允许自动创建时建桶，权限失败直接上报。"""
        with self._bucket_lock:
            if self._bucket_ready:
                return
            try:
                self._client.head_bucket(Bucket=self.bucket)
            except ClientError as exc:
                if not self._auto_create or exc.response["Error"]["Code"] not in (
                    "404", "NoSuchBucket", "NotFound"
                ):
                    raise
                options = {}
                if self._region != "us-east-1":
                    options["CreateBucketConfiguration"] = {"LocationConstraint": self._region}
                try:
                    self._client.create_bucket(Bucket=self.bucket, **options)
                except ClientError as conflict:
                    if conflict.response["Error"]["Code"] != "BucketAlreadyOwnedByYou":
                        raise
                    self._client.head_bucket(Bucket=self.bucket)
            self._bucket_ready = True

    async def ensure_ready(self) -> None:
        await asyncio.to_thread(self._ensure_ready)

    def _ensure_ready(self) -> None:
        try:
            with socket.create_connection(self._address, timeout=2):
                pass
        except OSError as exc:
            raise OSError("对象存储不可用（S3 端点不可达）") from exc
        try:
            with _s3_errors():
                self._ensure_bucket()
        except OSError as exc:
            raise OSError("对象存储不可用（无法访问桶）") from exc

    async def put_bytes(
        self, object_key: str, content: bytes, content_type: str
    ) -> StoredObject:
        return await asyncio.to_thread(self._put, object_key, content, content_type, True)

    async def put_derived(
        self, object_key: str, content: bytes, content_type: str
    ) -> StoredObject:
        """缩略图等派生对象保持固定 key，随原图引用一起被 GC。"""
        return await asyncio.to_thread(self._put, normalize_key(object_key), content, content_type, False)

    def _put(self, key: str, content: bytes, content_type: str, deduplicate: bool) -> StoredObject:
        with _s3_errors():
            self._ensure_bucket()
            if deduplicate:
                digest = hashlib.sha256(content).hexdigest()
                key = f"{_BLOB_PREFIX}/{_realm_of(key)}/{digest}"
                try:
                    stat = self._client.head_object(Bucket=self.bucket, Key=key)
                except ClientError as exc:
                    if exc.response["Error"]["Code"] not in ("404", "NoSuchKey", "NotFound"):
                        raise
                else:
                    return StoredObject(key, stat.get("ContentType") or content_type, stat["ContentLength"])
            self._client.put_object(Bucket=self.bucket, Key=key, Body=content, ContentType=content_type)
            return StoredObject(key, content_type, len(content))

    async def get_bytes(self, object_key: str) -> tuple[bytes, str]:
        return await asyncio.to_thread(self._get_bytes, normalize_key(object_key))

    def _get_bytes(self, key: str) -> tuple[bytes, str]:
        with _s3_errors():
            response = self._client.get_object(Bucket=self.bucket, Key=key)
            with closing(response["Body"]) as body:
                return body.read(), response.get("ContentType") or "application/octet-stream"

    async def iter_object(self, object_key: str, chunk_size: int = 1024 * 1024):
        """按块读取测试数据，提前退出也关闭流。"""
        with _s3_errors():
            response = await asyncio.to_thread(
                self._client.get_object, Bucket=self.bucket, Key=normalize_key(object_key)
            )
            with closing(response["Body"]) as body:
                while chunk := await asyncio.to_thread(body.read, chunk_size):
                    yield chunk

    async def delete(self, object_key: str) -> None:
        """内容寻址 blob 不直删，交给 storage_gc 统一回收。"""
        key = normalize_key(object_key)
        if not key.startswith(f"{_BLOB_PREFIX}/"):
            with _s3_errors():
                await asyncio.to_thread(self._client.delete_object, Bucket=self.bucket, Key=key)

    def list_blobs(self) -> list[tuple[str, datetime]]:
        with _s3_errors():
            pages = self._client.get_paginator("list_objects_v2").paginate(
                Bucket=self.bucket, Prefix=f"{_BLOB_PREFIX}/"
            )
            return [
                (obj["Key"], obj["LastModified"])
                for page in pages for obj in page.get("Contents", [])
            ]

    def list_resource_metadata(self, *, limit: int = 50_000) -> list[ObjectMetadata]:
        """Inventory metadata only; never download payloads or silently truncate."""
        with _s3_errors():
            result: list[ObjectMetadata] = []
            pages = self._client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket)
            for page in pages:
                for obj in page.get("Contents", []):
                    if len(result) >= limit:
                        raise OSError("Resource inventory exceeds the scan limit")
                    result.append(ObjectMetadata(
                        obj["Key"], obj["Size"], obj["LastModified"],
                    ))
            return result

    def remove_blobs(self, keys: list[str]) -> int:
        """只供 GC 删除确认无引用的 blob，部分失败不计入成功数。"""
        if any(not key.startswith(f"{_BLOB_PREFIX}/") for key in keys):
            raise ValueError("GC 只能删除 blobs/ 下的对象")
        removed = 0
        with _s3_errors():
            for idx in range(0, len(keys), 500):
                batch = keys[idx : idx + 500]
                result = self._client.delete_objects(
                    Bucket=self.bucket, Delete={"Objects": [{"Key": key} for key in batch]}
                )
                for error in result.get("Errors", []):
                    logger.warning("storage gc 删除失败: %s %s", error.get("Key"), error.get("Code"))
                removed += len(result.get("Deleted", []))
        return removed


_storage: S3Storage | None = None


def get_storage() -> S3Storage:
    global _storage
    if _storage is None:
        _storage = S3Storage()
    return _storage


__all__ = [
    "S3Storage",
    "StoredObject",
    "get_storage",
    "normalize_key",
    "_PUBLIC_FILE_PREFIX",
]