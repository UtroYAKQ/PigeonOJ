"""Read-only metadata inventory. No storage mutation or deletion entrypoint."""
from __future__ import annotations

import asyncio
import logging
from contextlib import aclosing
from datetime import UTC, datetime
import codecs
from uuid import UUID, uuid4
from typing import Protocol

from pydantic import BaseModel, ValidationError
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import SQLAlchemyError

from app.core.exceptions import APIError, RESOURCE_STATE_CONFLICT, RESOURCE_NOT_FOUND, SYSTEM_UPSTREAM_FAILURE
from app.core.redis import get_redis
from app.core.storage import get_storage
from app.schemas.resource import (
    ResourceItem, ResourceKind, ResourcePage, ResourcePreview,
    ResourceSnapshot, ResourceStatus, ResourceSummary,
)
from app.services.storage_maintenance import managed_blob_kind_and_base, scan_referenced_keys
from app.models.user import User
from app.utils.datetime import ensure_utc

class ProblemManagePort(Protocol):
    async def require_manage(self, user: object, problem_id: UUID) -> object: ...


logger = logging.getLogger(__name__)
_INVENTORY_KEY = "storage:admin:inventory:readonly:v1"
_SCAN_LOCK = _INVENTORY_KEY + ":scan-lock"
_INVENTORY_TTL = 120
_PREVIEW_BYTES = 64 * 1024


def _status(kind: str, base: str, refs: set[str] | None) -> ResourceStatus:
    if kind == "other" or refs is None:
        return "unknown"
    return "referenced" if base in refs else "unreferenced"


def _storage_failure() -> APIError:
    return APIError(SYSTEM_UPSTREAM_FAILURE, "资源扫描失败，请稍后重试", 503)


async def _scan(db: AsyncSession) -> ResourceSnapshot:
    try:
        objects = await asyncio.to_thread(get_storage().list_resource_metadata)
    except OSError as exc:
        raise _storage_failure() from exc
    try:
        refs = await scan_referenced_keys(db, strict=True)
    except (SQLAlchemyError, ValueError, TypeError, KeyError) as exc:
        # The ordinary inventory must remain usable, but never call unknown refs
        # unreferenced. The transaction is only a read transaction.
        await db.rollback()
        logger.warning("Resource reference scan incomplete", exc_info=exc)
        refs = None
    now = datetime.now(UTC)
    rows = []
    for obj in objects:
        kind, base = managed_blob_kind_and_base(obj.object_key)
        modified = ensure_utc(obj.last_modified)
        rows.append(ResourceItem(
            object_key=obj.object_key, kind=kind,
            status=_status(kind, base, refs),
            size=obj.size, last_modified=modified,
        ))
    rows.sort(key=lambda row: (row.last_modified, row.object_key), reverse=True)
    return ResourceSnapshot(scanned_at=now, scan_complete=refs is not None, items=rows)


class InventoryIndex(BaseModel):
    version: UUID
    scanned_at: datetime
    scan_complete: bool
    summary: ResourceSummary


def _summary(snapshot: ResourceSnapshot) -> ResourceSummary:
    return ResourceSummary(
        count=len(snapshot.items), bytes=sum(row.size for row in snapshot.items),
        referenced_count=sum(row.status == "referenced" for row in snapshot.items),
        unreferenced_count=sum(row.status == "unreferenced" for row in snapshot.items),
    )


def _matches(row: ResourceItem, needle: str, kind: ResourceKind | None,
             status: ResourceStatus | None) -> bool:
    return (
        (kind is None or row.kind == kind)
        and (status is None or row.status == status)
        and (not needle or needle in row.object_key.casefold())
    )


def _page_from_snapshot(snapshot: ResourceSnapshot, *, page: int, page_size: int,
                        keyword: str | None, kind: ResourceKind | None,
                        status: ResourceStatus | None) -> ResourcePage:
    needle = (keyword or "").strip().casefold()
    rows = [row for row in snapshot.items if _matches(row, needle, kind, status)]
    offset = (page - 1) * page_size
    return ResourcePage(
        scanned_at=snapshot.scanned_at, scan_complete=snapshot.scan_complete,
        summary=_summary(snapshot), items=rows[offset:offset + page_size],
        total=len(rows), page=page, page_size=page_size,
    )


def _keys(version: UUID) -> tuple[str, str]:
    return f"{_INVENTORY_KEY}:{version}:index", f"{_INVENTORY_KEY}:{version}:rows"


async def _publish_snapshot(snapshot: ResourceSnapshot) -> None:
    """Publish only after all immutable versioned keys are written."""
    meta = InventoryIndex(version=uuid4(), scanned_at=snapshot.scanned_at,
                          scan_complete=snapshot.scan_complete, summary=_summary(snapshot))
    index_key, rows_key = _keys(meta.version)
    redis = get_redis()
    pipe = redis.pipeline(transaction=True)
    for start in range(0, len(snapshot.items), 1000):
        chunk = snapshot.items[start:start + 1000]
        pipe.rpush(index_key, *(f"{row.kind}|{row.status}|{row.object_key}" for row in chunk))
        pipe.hset(rows_key, mapping={row.object_key: row.model_dump_json() for row in chunk})
    if snapshot.items:
        # Leave a short grace for readers who already obtained an older version.
        pipe.expire(index_key, _INVENTORY_TTL + 30)
        pipe.expire(rows_key, _INVENTORY_TTL + 30)
    pipe.set(_INVENTORY_KEY, meta.model_dump_json(), ex=_INVENTORY_TTL)
    await pipe.execute()


async def _read_cached_page(*, page: int, page_size: int, keyword: str | None,
                            kind: ResourceKind | None,
                            status: ResourceStatus | None) -> ResourcePage | None:
    redis = get_redis()
    raw_meta = await redis.get(_INVENTORY_KEY)
    if raw_meta is None:
        return None
    try:
        meta = InventoryIndex.model_validate_json(raw_meta)
        index_key, rows_key = _keys(meta.version)
        if meta.summary.count and await redis.llen(index_key) != meta.summary.count:
            return None
        offset = (page - 1) * page_size
        needle = (keyword or "").strip().casefold()
        if not needle and kind is None and status is None:
            total = meta.summary.count
            entries = await redis.lrange(index_key, offset, offset + page_size - 1)
            keys = [entry.split("|", 2)[2] for entry in entries]
        else:
            # Search the compact index only, never decode every ResourceItem
            # just to render a filtered page.
            keys = []
            for entry in await redis.lrange(index_key, 0, -1):
                item_kind, item_status, key = entry.split("|", 2)
                if ((kind is None or item_kind == kind)
                    and (status is None or item_status == status)
                    and (not needle or needle in key.casefold())):
                    keys.append(key)
            total = len(keys)
            keys = keys[offset:offset + page_size]
        raw_rows = await redis.hmget(rows_key, keys) if keys else []
        if any(raw is None for raw in raw_rows):
            return None
        return ResourcePage(
            scanned_at=meta.scanned_at, scan_complete=meta.scan_complete,
            summary=meta.summary, items=[ResourceItem.model_validate_json(raw) for raw in raw_rows],
            total=total, page=page, page_size=page_size,
        )
    except (ValidationError, ValueError, IndexError):
        return None


async def list_resources(
    db: AsyncSession, *, page: int, page_size: int, keyword: str | None,
    kind: ResourceKind | None, status: ResourceStatus | None, refresh: bool,
) -> ResourcePage:
    query = dict(page=page, page_size=page_size, keyword=keyword, kind=kind, status=status)
    redis = get_redis()
    lock_token = uuid4().hex
    locked = False
    try:
        if not refresh:
            cached = await _read_cached_page(**query)
            if cached is not None:
                return cached
        locked = bool(await redis.set(_SCAN_LOCK, lock_token, nx=True, ex=120))
        if not locked:
            cached = await _read_cached_page(**query)
            if cached is not None:
                return cached
            raise APIError(RESOURCE_STATE_CONFLICT, "资源正在扫描，请稍后重试", 409)
        # A second request may have published a snapshot while we waited.
        if not refresh:
            cached = await _read_cached_page(**query)
            if cached is not None:
                return cached
        snapshot = await _scan(db)
        try:
            await _publish_snapshot(snapshot)
        except RedisError:
            pass
        return _page_from_snapshot(snapshot, **query)
    except RedisError:
        return _page_from_snapshot(await _scan(db), **query)
    finally:
        if locked:
            try:
                await redis.eval(
                    "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) end return 0",
                    1, _SCAN_LOCK, lock_token,
                )
            except RedisError:
                pass



async def preview_judge_resource(
    db: AsyncSession, problems: ProblemManagePort, admin: User, object_key: str,
) -> ResourcePreview:
    """Only current, manageable problem data, never arbitrary private blobs.

    No full-file read; binary snapshots and orphaned/private-message objects
    have no text preview. Query active and staged test case sets, not old
    versions that are retained solely for historical judging records.
    """
    kind, _ = managed_blob_kind_and_base(object_key)
    if kind != "private":
        raise APIError(RESOURCE_NOT_FOUND, "资源不可预览", 404)
    row = (await db.execute(text("""
        SELECT p.id, p.title FROM test_cases AS tc
        JOIN problems AS p ON p.id = tc.problem_id
        WHERE (tc.input_oss_id = :key OR tc.expected_output_oss_id = :key)
          AND (p.active_case_ids ? CAST(tc.id AS text) OR
               p.pending_case_ids ? CAST(tc.id AS text))
        UNION
        SELECT p.id, p.title FROM problems AS p
        WHERE p.spj_oss_id = :key OR p.pending_spj_oss_id = :key
        LIMIT 1
        """), {"key": object_key})).first()
    if row is None:
        raise APIError(RESOURCE_NOT_FOUND, "资源不可预览", 404)
    await problems.require_manage(admin, row[0])
    data = bytearray()
    try:
        async with aclosing(get_storage().iter_object(object_key, chunk_size=16 * 1024)) as stream:
            async for chunk in stream:
                remaining = _PREVIEW_BYTES + 1 - len(data)
                data.extend(chunk[:remaining])
                if len(data) > _PREVIEW_BYTES:
                    break
    except OSError as exc:
        raise _storage_failure() from exc
    truncated = len(data) > _PREVIEW_BYTES
    raw = bytes(data[:_PREVIEW_BYTES])
    try:
        content = codecs.getincrementaldecoder("utf-8")().decode(raw, final=not truncated)
        if any(ord(char) < 32 and char not in "\t\n\r" for char in content):
            content = None
    except UnicodeDecodeError:
        content = None
    return ResourcePreview(content=content, truncated=truncated, problem_title=row[1])


class ResourceService:
    """Admin resource query facade, constructed by the API dependency provider."""

    def __init__(self, db: AsyncSession, problems: ProblemManagePort) -> None:
        self.db = db
        self.problems = problems

    async def list(
        self, *, page: int, page_size: int, keyword: str | None,
        kind: ResourceKind | None, status: ResourceStatus | None, refresh: bool,
    ) -> ResourcePage:
        return await list_resources(
            self.db, page=page, page_size=page_size, keyword=keyword,
            kind=kind, status=status, refresh=refresh,
        )

    async def preview(self, admin: User, object_key: str) -> ResourcePreview:
        return await preview_judge_resource(self.db, self.problems, admin, object_key)
