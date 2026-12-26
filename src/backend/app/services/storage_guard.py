"""Bounded, non-destructive reconciliation of S3 metadata with PostgreSQL.

A page refresh adds/updates entries observed in storage. Absence from a page
is never evidence of physical deletion; externally removed entries may remain
in the catalog pending explicit verification. The list endpoint reads PostgreSQL.
Scanning advances one cursor page in an
explicit operator action; it never downloads bodies, creates a bucket or erases
an object. Zero indexed references are not proof of safe deletion.
"""

from __future__ import annotations

import asyncio
import json
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    APIError,
    RESOURCE_STATE_CONFLICT,
    SYSTEM_UPSTREAM_FAILURE,
)
from app.core.storage import get_storage
from app.core.storage_catalog_io import family_lock, wrapped_io
from app.core.storage_keys import managed_blob_kind_and_base as classify

# Exact predicate shared with the list. Only single canonical originals without
# *any* known variant are eligible. Public files can have external or draft
# references and are never eligible, regardless of tracked reference count.
_ELIGIBLE = """
    c.metadata_complete AND c.references_complete
    AND o.state = {state} AND o.object_key=o.base_key
    AND o.kind IN ('private','inbox')
    AND o.object_key ~ ('^blobs/' || o.kind || '/[0-9a-f]{{64}}$')
    AND o.size >= 0 AND nullif(o.etag,'') IS NOT NULL
    AND o.last_modified < statement_timestamp() - interval '30 days'
    AND o.touched_at < statement_timestamp() - interval '30 days'
    AND NOT EXISTS (SELECT 1 FROM storage_objects sibling
                    WHERE sibling.base_key=o.base_key AND sibling.object_key<>o.object_key)
    AND NOT EXISTS (SELECT 1 FROM storage_references r WHERE r.object_key=o.base_key)
"""
CAN_CLEANUP_SQL = _ELIGIBLE.format(state="'present'")
CAN_RETRY_CLEANUP_SQL = _ELIGIBLE.format(state="'deleting'")
_PAGE_SIZE = 200


async def reconcile_metadata_page(db: AsyncSession):
    state = (
        (
            await db.execute(
                text("""
        SELECT cursor,scanned_at,metadata_complete,statement_timestamp() AS started
        FROM storage_catalog_state WHERE id=1
    """)
            )
        )
        .mappings()
        .one()
    )
    try:
        rows, cursor = await asyncio.to_thread(
            get_storage().inspect_metadata_page,
            state["cursor"],
            _PAGE_SIZE,
        )
        values = []
        for obj in rows:
            key = obj["Key"]
            kind, base = classify(key)
            values.append(
                {
                    "object_key": key,
                    "base_key": base,
                    "kind": kind,
                    "size": obj["Size"],
                    "modified": obj["LastModified"].isoformat(),
                    "etag": obj.get("ETag"),
                }
            )
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise APIError(SYSTEM_UPSTREAM_FAILURE, "资源扫描失败，请稍后重试", 503) from exc
    # Network round trip above takes no catalog lock. Compare the durable cursor
    # and the completed-pass timestamp after acquiring it; two admins refreshing
    # concurrently cannot write the same stale page or rewind each other's pass.
    current = (
        (
            await db.execute(
                text("""
        SELECT cursor,scanned_at,metadata_complete FROM storage_catalog_state WHERE id=1 FOR UPDATE
    """)
            )
        )
        .mappings()
        .one()
    )
    if any(current[name] != state[name] for name in ("cursor", "scanned_at", "metadata_complete")):
        return {"processed": 0, "complete": current["metadata_complete"]}
    if values:
        await db.execute(
            text("""
            INSERT INTO storage_objects AS o
                (object_key,base_key,kind,size,last_modified,etag,touched_at,state)
            SELECT object_key,base_key,kind,size,modified,etag,statement_timestamp(),'present'
            FROM jsonb_to_recordset(cast(:rows AS jsonb)) AS p(
                object_key text,base_key text,kind text,size bigint,modified timestamptz,etag text)
            ORDER BY object_key
            ON CONFLICT (object_key) DO UPDATE SET
                base_key=EXCLUDED.base_key,kind=EXCLUDED.kind,size=EXCLUDED.size,
                last_modified=EXCLUDED.last_modified,etag=EXCLUDED.etag,state='present'
            WHERE o.state IN ('unknown','present') AND o.touched_at<=:started
        """),
            {"rows": json.dumps(values), "started": state["started"]},
        )
    await db.execute(
        text("""
        UPDATE storage_catalog_state SET cursor=:cursor, metadata_complete=:complete,
            scanned_at=CASE WHEN :complete THEN statement_timestamp() ELSE scanned_at END WHERE id=1
    """),
        {"cursor": cursor, "complete": cursor is None},
    )
    return {"processed": len(values), "complete": cursor is None}


class StorageInventoryService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def reconcile(self):
        return await reconcile_metadata_page(self.db)

    async def cleanup(
        self,
        key: str,
        confirmed: bool,
        retry: bool = False,
        *,
        actor_id: UUID,
        request_id: str | None,
    ):
        """Explicitly start or resume a single-key, version-fenced cleanup."""
        kind, base = classify(key)
        if confirmed is not True or key != base or kind not in {"private", "inbox"}:
            raise _blocked()
        db = self.db
        storage = get_storage()
        if not retry:
            row = await _eligible_locked(db, key, "present")
            if row is None:
                raise _blocked()
            await _require_unversioned(storage)
            await _head_matches(storage, key, row)
            await db.execute(
                text("""UPDATE storage_objects
                    SET state='deleting', cleanup_requested_by=:actor,
                        cleanup_request_id=:request_id, cleanup_requested_at=clock_timestamp(),
                        cleanup_completed_by=NULL, cleanup_completion_request_id=NULL,
                        cleanup_completed_at=NULL
                    WHERE object_key=:key"""),
                {"key": key, "actor": actor_id, "request_id": request_id},
            )
            await db.commit()

        # Only an existing durable fence may be resumed. The same lock and
        # all eligibility checks still apply; never release the fence on error.
        row = await _eligible_locked(db, key, "deleting")
        if row is None:
            raise _blocked()
        if retry:
            await _require_unversioned(storage)
        exists = await _head_matches(storage, key, row, allow_missing=retry)
        if exists:
            try:
                await wrapped_io(storage.delete_matching, key, row["etag"])
            except OSError as exc:
                raise _unavailable() from exc
        else:
            # Generic 404 cannot establish absence if the bucket itself is
            # missing or unconfirmed. Re-check its status after the HEAD.
            await _require_unversioned(storage)
        await db.execute(
            text("""UPDATE storage_objects
                SET state='deleted', cleanup_completed_by=:actor,
                    cleanup_completion_request_id=:request_id, cleanup_completed_at=clock_timestamp()
                WHERE object_key=:key"""),
            {"key": key, "actor": actor_id, "request_id": request_id},
        )
        await db.commit()
        return {"removed": True}


def _blocked() -> APIError:
    return APIError(RESOURCE_STATE_CONFLICT, "资源当前不可清理", 409)


def _unavailable() -> APIError:
    return APIError(SYSTEM_UPSTREAM_FAILURE, "对象存储状态未确认，未完成清理", 503)


async def _eligible_locked(db: AsyncSession, key: str, expected: str):
    await db.execute(text("SELECT id FROM storage_catalog_state WHERE id=1 FOR SHARE"))
    await family_lock(db, key)
    predicate = CAN_CLEANUP_SQL if expected == "present" else CAN_RETRY_CLEANUP_SQL
    return (
        (
            await db.execute(
                text(f"""
        SELECT o.size,o.last_modified,o.etag FROM storage_objects o
        CROSS JOIN storage_catalog_state c WHERE c.id=1 AND o.object_key=:key
        AND ({predicate}) FOR UPDATE OF o
    """),
                {"key": key},
            )
        )
        .mappings()
        .one_or_none()
    )


async def _require_unversioned(storage):
    try:
        await asyncio.to_thread(storage.require_unversioned_bucket)
    except OSError as exc:
        raise _unavailable() from exc


async def _head_matches(storage, key, row, *, allow_missing: bool = False) -> bool:
    try:
        stat = await asyncio.to_thread(storage.inspect_object, key)
    except OSError as exc:
        raise _unavailable() from exc
    if stat is None and allow_missing:
        return False
    if not stat or (row["size"], row["last_modified"], row["etag"]) != (
        stat.get("ContentLength"),
        stat.get("LastModified"),
        stat.get("ETag"),
    ):
        raise _blocked()
    return True
