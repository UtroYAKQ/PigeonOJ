"""Serialize application storage mutations with PostgreSQL's reference writer.

The family lock is acquired *before* S3 HEAD/PUT, including dedup hits. Business
writers reuse their transaction so repeated content in one import never waits on
its own reference trigger. Standalone uploads create a short transaction.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from typing import TypeVar

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage_keys import managed_blob_kind_and_base as classify

_ACTIVE: ContextVar[tuple[asyncio.Task, AsyncSession] | None] = ContextVar(
    "storage_upload_session",
    default=None,
)
T = TypeVar("T")


@contextmanager
def storage_transaction(db: AsyncSession):
    token = _ACTIVE.set((asyncio.current_task(), db))
    try:
        yield
    finally:
        _ACTIVE.reset(token)


@asynccontextmanager
async def write_transaction():
    current = _ACTIVE.get()
    if current is not None and current[0] is asyncio.current_task():
        yield current[1]
    else:
        from app.core.database import SessionLocal

        async with SessionLocal.begin() as db:
            yield db


async def family_lock(db: AsyncSession, base: str) -> None:
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:base, 0))"), {"base": base})


async def wrapped_io(call: Callable[..., T], *args) -> T:
    """Do not release the database lock while a cancelled S3 worker is running."""
    future = asyncio.create_task(asyncio.to_thread(call, *args))
    cancelled = False
    while not future.done():
        try:
            await asyncio.shield(future)
        except asyncio.CancelledError:
            cancelled = True
    if cancelled:
        # Retrieve an eventual exception; caller rolls back this transaction.
        future.exception()
        raise asyncio.CancelledError
    return future.result()


async def register_put(key: str, write: Callable, content: bytes, content_type: str, deduplicate: bool):
    kind, base = classify(key)
    async with write_transaction() as db:
        await family_lock(db, base)
        states = dict(
            (
                await db.execute(
                    text("""
            SELECT object_key,state FROM storage_objects
            WHERE object_key IN (:key,:base) FOR UPDATE
        """),
                    {"key": key, "base": base},
                )
            ).all()
        )
        if "deleting" in states.values() or (key != base and states.get(base) == "deleted"):
            raise OSError("对象正在清理，不能写入")
        # A new original upload may recreate a fully deleted object. A thumbnail
        # may not recreate its missing/deleted parent; its visibility derives from it.
        stored, etag, modified = await wrapped_io(
            write,
            key,
            content,
            content_type,
            deduplicate and states.get(key) != "deleted",
        )
        await db.execute(
            text("""
            INSERT INTO storage_objects
                (object_key,base_key,kind,size,last_modified,etag,touched_at,state)
            VALUES (:key,:base,:kind,:size,:modified,
                    :etag,statement_timestamp(),'present')
            ON CONFLICT (object_key) DO UPDATE SET state='present',
                base_key=EXCLUDED.base_key,kind=EXCLUDED.kind,size=EXCLUDED.size,
                etag=EXCLUDED.etag,last_modified=EXCLUDED.last_modified,
                touched_at=statement_timestamp()
        """),
            {"key": key, "base": base, "kind": kind, "size": stored.size, "etag": etag, "modified": modified},
        )
        return stored
