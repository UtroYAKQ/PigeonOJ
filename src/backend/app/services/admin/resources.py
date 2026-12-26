"""PostgreSQL-paginated resource catalog and permission-checked preview."""
from __future__ import annotations

import codecs
from contextlib import aclosing
from typing import Protocol
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND, SYSTEM_UPSTREAM_FAILURE
from app.core.storage import get_storage
from app.models.user import User
from app.schemas.resource import ResourceItem, ResourceKind, ResourcePage, ResourcePreview, ResourceStatus, ResourceSummary
from app.services.storage_guard import CAN_CLEANUP_SQL, CAN_RETRY_CLEANUP_SQL
from app.core.storage_keys import managed_blob_kind_and_base


class ProblemManagePort(Protocol):
    async def require_manage(self, user: object, problem_id: UUID) -> object: ...


_PREVIEW_BYTES = 64 * 1024


def _storage_failure() -> APIError:
    return APIError(SYSTEM_UPSTREAM_FAILURE, "资源读取失败，请稍后重试", 503)


# A reference to the base content keeps its derived thumbnails alive too.
# Reference absence is meaningful only after both catalog scans are complete.
_STATUS_SQL = """
    CASE
        WHEN EXISTS (SELECT 1 FROM storage_references AS r WHERE r.object_key = o.base_key)
            THEN 'referenced'
        WHEN c.references_complete IS NOT TRUE OR c.metadata_complete IS NOT TRUE
            OR o.state <> 'present' OR o.kind = 'other'
            OR (o.kind IN ('public', 'thumbnail') AND COALESCE(cardinality(c.owned_origins), 0) = 0)
            THEN 'unknown'
        ELSE 'unreferenced'
    END
"""


async def list_resources(
    db: AsyncSession, *, page: int, page_size: int, keyword: str | None,
    kind: ResourceKind | None, status: ResourceStatus | None, refresh: bool,
) -> ResourcePage:
    """Read one consistent SQL snapshot; GET never scans RustFS or business tables.

    Count/filter/order in PostgreSQL, and aggregate reference sources only for
    the chosen page. The old refresh parameter deliberately does not trigger I/O.
    """
    conditions = []
    params = {"page_size": page_size, "offset": min((page - 1) * page_size, 2**63 - 1)}
    needle = (keyword or "").strip()
    if needle:
        # Literal substring, not a SQL wildcard pattern.
        conditions.append("position(lower(:needle) in lower(object_key)) > 0")
        params["needle"] = needle
    if kind is not None:
        conditions.append("kind = :kind")
        params["kind"] = kind
    if status is not None:
        conditions.append("status = :status")
        params["status"] = status
    where = " AND ".join(conditions) if conditions else "TRUE"

    # Only fixed predicates and shared guard SQL are interpolated. Every
    # request-supplied value is passed as a bound parameter.
    result = await db.execute(text(f"""
        WITH classified AS MATERIALIZED (
            SELECT o.object_key, o.kind, o.size, o.last_modified, {_STATUS_SQL} AS status
            FROM storage_objects AS o
            LEFT JOIN storage_catalog_state AS c ON c.id = 1
            WHERE o.state <> 'deleted'
        ),
        overview AS (
            SELECT count(*) AS resource_count, COALESCE(sum(size), 0) AS bytes,
                   count(*) FILTER (WHERE status = 'referenced') AS referenced_count,
                   count(*) FILTER (WHERE status = 'unreferenced') AS unreferenced_count
            FROM classified
        ),
        matched AS MATERIALIZED (
            SELECT * FROM classified WHERE {where}
        ),
        matched_count AS (
            SELECT count(*) AS total FROM matched
        ),
        page_rows AS (
            SELECT *
            FROM matched
            ORDER BY last_modified DESC NULLS LAST, object_key DESC
            LIMIT :page_size OFFSET :offset
        )
        SELECT c.scanned_at, COALESCE(c.references_complete, false) AS references_complete,
               COALESCE(c.metadata_complete, false) AS metadata_complete,
               overview.*, matched_count.total,
               p.object_key, p.kind, p.size, p.last_modified, p.status,
               COALESCE(refs.reference_count, 0) AS reference_count,
               COALESCE(refs.reference_sources, '[]'::jsonb) AS reference_sources,
               CASE WHEN p.object_key IS NULL THEN false
                    ELSE COALESCE(({CAN_CLEANUP_SQL}), false)
               END AS can_cleanup,
               COALESCE(o.state = 'deleting', false) AS cleanup_pending,
               CASE WHEN p.object_key IS NULL THEN false
                    ELSE COALESCE(({CAN_RETRY_CLEANUP_SQL}), false)
               END AS can_retry_cleanup
        FROM overview
        CROSS JOIN matched_count
        LEFT JOIN storage_catalog_state AS c ON c.id = 1
        LEFT JOIN page_rows AS p ON true
        LEFT JOIN storage_objects AS o ON o.object_key = p.object_key
        LEFT JOIN LATERAL (
            SELECT sum(grouped.source_count)::bigint AS reference_count,
                   jsonb_agg(jsonb_build_object('source_type', grouped.source_type,
                                                'count', grouped.source_count)
                             ORDER BY grouped.source_type) AS reference_sources
            FROM (
                SELECT r.source_type, count(*) AS source_count
                FROM storage_references AS r
                WHERE r.object_key = o.base_key
                GROUP BY r.source_type
            ) AS grouped
        ) AS refs ON true
        ORDER BY p.last_modified DESC NULLS LAST, p.object_key DESC
    """), params)
    rows = result.mappings().all()
    stats = rows[0]  # Aggregate CTEs each produce one row, even on an empty page.
    return ResourcePage(
        scanned_at=stats["scanned_at"],
        scan_complete=stats["references_complete"] and stats["metadata_complete"],
        references_complete=stats["references_complete"],
        metadata_complete=stats["metadata_complete"],
        summary=ResourceSummary(
            count=stats["resource_count"], bytes=int(stats["bytes"]),
            referenced_count=stats["referenced_count"], unreferenced_count=stats["unreferenced_count"],
        ),
        items=[
            ResourceItem(
                object_key=row["object_key"], kind=row["kind"], status=row["status"],
                size=row["size"], last_modified=row["last_modified"],
                reference_count=row["reference_count"], reference_sources=row["reference_sources"],
                can_cleanup=row["can_cleanup"], cleanup_pending=row["cleanup_pending"],
                can_retry_cleanup=row["can_retry_cleanup"],
            )
            for row in rows if row["object_key"] is not None
        ],
        total=stats["total"], page=page, page_size=page_size,
    )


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
