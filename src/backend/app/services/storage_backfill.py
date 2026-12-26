"""Resumable, bounded backfill of reference edges without touching business data."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.storage_catalog_v1 import SOURCES, key_array


async def backfill_reference_page(db: AsyncSession, *, limit: int = 100) -> bool:
    """Return True when finished. Caller commits each page, including its progress.

    Never skip locked rows: an older UUID that was merely locked is not done.
    Writes arriving behind the cursor are already covered by the installed triggers.
    """
    if not 1 <= limit <= 500:
        raise ValueError("limit must be 1..500")
    state = (
        await db.execute(
            text("""SELECT ref_table,ref_cursor,references_complete,owned_origins
        FROM storage_catalog_state WHERE id=1 FOR UPDATE""")
        )
    ).one()
    if state.references_complete:
        return True
    tables = tuple(SOURCES)
    table = tables[state.ref_table]  # static, ordered schema identifiers
    where = "WHERE id > :cursor" if state.ref_cursor is not None else ""
    bind = {"limit": limit, "cursor": state.ref_cursor}
    ids = list(
        await db.scalars(
            text(f"""SELECT id FROM {table} {where}
        ORDER BY id LIMIT :limit FOR UPDATE"""),
            bind,
        )
    )
    if ids:
        # A second statement gets a fresh READ COMMITTED snapshot after waiting
        # for locks; edits cannot slip between projection and checkpoint.
        keys = key_array(table, "s", "CAST(:origins AS text[])")
        await db.execute(
            text(f"""SELECT storage_v1_sync('{table}',s.id,{keys})
            FROM {table} s WHERE s.id=ANY(CAST(:ids AS uuid[])) ORDER BY s.id"""),
            {"ids": ids, "origins": state.owned_origins},
        )
    next_table = state.ref_table + (len(ids) < limit)
    complete = next_table == len(tables)
    await db.execute(
        text("""UPDATE storage_catalog_state SET ref_cursor=:cursor,
        ref_table=:n,references_complete=:ready WHERE id=1"""),
        {"cursor": ids[-1] if len(ids) == limit else None, "n": next_table, "ready": complete},
    )
    return complete


async def add_configured_origins(db: AsyncSession, origins: list[str]) -> bool:
    """Keep former canonical origins as aliases; a host rename must not orphan files.

    This explicit, rare operation takes short write barriers. No full source scan
    is done under them. Every writer after commit uses the new allowlist, while
    pre-change writers finish before the reference cursor is reset.
    """
    await db.execute(text("SET LOCAL lock_timeout='2s'"))
    await db.execute(text("LOCK TABLE " + ",".join(SOURCES) + " IN SHARE ROW EXCLUSIVE MODE"))
    current = set(
        (await db.scalars(text("SELECT owned_origins FROM storage_catalog_state WHERE id=1 FOR UPDATE"))).one()
    )
    updated = sorted(current | set(origins))
    if set(updated) == current:
        return False
    await db.execute(
        text("""UPDATE storage_catalog_state SET owned_origins=CAST(:origins AS text[]),
        references_complete=false,ref_table=0,ref_cursor=NULL WHERE id=1"""),
        {"origins": updated},
    )
    return True


async def read_referenced_keys(db: AsyncSession) -> set[str]:
    """Read complete catalog references for migration verification, never scan/delete storage."""
    complete = await db.scalar(text("SELECT references_complete FROM storage_catalog_state WHERE id=1"))
    if not complete:
        raise RuntimeError("资源引用索引尚未就绪")
    return set(await db.scalars(text("SELECT DISTINCT object_key FROM storage_references")))
