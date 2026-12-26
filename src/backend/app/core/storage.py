"""通用 S3 对象存储工具。

对象按内容寻址（sha256）存储，天然支持秒传与跨业务去重：
- 同一内容只落一个 blob，上传时先 stat，命中即直接复用；
- 删除不直接删共享 blob，业务操作不物理删除对象（包括旧路径）；
- 公开图片（头像 / 题面插图 / 站点 Logo）与私有数据（测试点 / SPJ）分域。
"""
from __future__ import annotations

import asyncio
import hashlib
import socket
from contextlib import closing, contextmanager
from dataclasses import dataclass
from threading import Lock
from urllib.parse import unquote, urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.storage_catalog_io import register_put
from app.settings.config import get_settings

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
        digest = await asyncio.to_thread(lambda: hashlib.sha256(content).hexdigest())
        key = f"{_BLOB_PREFIX}/{_realm_of(object_key)}/{digest}"
        return await register_put(key, self._put, content, content_type, True)

    async def put_derived(
        self, object_key: str, content: bytes, content_type: str
    ) -> StoredObject:
        """缩略图等派生对象保持固定 key，归属于同一原图。"""
        return await register_put(normalize_key(object_key), self._put, content, content_type, False)

    def _put(self, key: str, content: bytes, content_type: str, deduplicate: bool):
        with _s3_errors():
            self._ensure_bucket()
            if deduplicate:
                try:
                    stat = self._client.head_object(Bucket=self.bucket, Key=key)
                except ClientError as exc:
                    if exc.response["Error"]["Code"] not in ("404", "NoSuchKey", "NotFound"):
                        raise
                else:
                    stored = StoredObject(key, stat.get("ContentType") or content_type, stat["ContentLength"])
                    return stored, stat.get("ETag"), stat.get("LastModified")
            result = self._client.put_object(Bucket=self.bucket, Key=key, Body=content, ContentType=content_type)
            # PUT has no authoritative LastModified. Obtain exact storage metadata
            # once on a new physical write; a dedup hit already had its one HEAD.
            stat = self._client.head_object(Bucket=self.bucket, Key=key)
            if stat["ContentLength"] != len(content) or (
                result.get("ETag") and stat.get("ETag") != result["ETag"]
            ):
                raise OSError("上传后对象校验失败")
            return StoredObject(key, content_type, len(content)), stat.get("ETag"), stat.get("LastModified")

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

    def inspect_metadata_page(self, cursor: str | None, limit: int):
        """Read one bounded page of object metadata. Never creates the bucket."""
        with _s3_errors():
            options = {"ContinuationToken": cursor} if cursor else {}
            page = self._client.list_objects_v2(Bucket=self.bucket, MaxKeys=limit, **options)
        contents = page.get("Contents", [])
        token = page.get("NextContinuationToken")
        if len(contents) > limit or (page.get("IsTruncated") and (not token or token == cursor)):
            raise OSError("对象清单分页不完整")
        return contents, token if page.get("IsTruncated") else None

    def inspect_object(self, key: str):
        """HEAD only; a missing bucket/forbidden/timeout is not absence."""
        with _s3_errors():
            try:
                return self._client.head_object(Bucket=self.bucket, Key=key)
            except ClientError as exc:
                if exc.response["Error"]["Code"] not in ("404", "NoSuchKey", "NotFound"):
                    raise
                return None

    def require_unversioned_bucket(self) -> None:
        """Do not confuse a delete marker in a versioned bucket with removal."""
        with _s3_errors():
            result = self._client.get_bucket_versioning(Bucket=self.bucket)
        if (result.get("ResponseMetadata", {}).get("HTTPStatusCode") != 200
                or result.get("Status") is not None or result.get("MFADelete") == "Enabled"):
            raise OSError("桶版本保护状态不允许永久清理")

    def delete_matching(self, key: str, etag: str) -> None:
        """Called only for one durable catalog reservation; fail closed on unsupported IfMatch."""
        with _s3_errors():
            self.require_unversioned_bucket()
            deleted = self._client.delete_object(Bucket=self.bucket, Key=key, IfMatch=etag)
            if deleted.get("DeleteMarker") or deleted.get("VersionId") is not None:
                raise OSError("存储返回了删除标记，无法确认文件已清理")
            if self.inspect_object(key) is not None:
                raise OSError("对象仍然存在")
            self.require_unversioned_bucket()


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