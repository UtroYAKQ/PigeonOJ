"""Validate real PostgreSQL constraints through the Alembic upgrade."""
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from .test_personal_practice_migration import _upgrade, migration_database as migration_database


@pytest.mark.no_db
async def test_join_request_and_review_have_separate_unique_source_slots(migration_database):
    _upgrade(migration_database, "0089_user_code_drafts")
    engine = create_async_engine(migration_database, poolclass=NullPool)
    source = uuid4()
    insert = text("INSERT INTO system_events(id, kind, source_id) VALUES(:id, :kind, :source)")
    try:
        async with engine.begin() as conn:
            await conn.execute(insert, {"id": uuid4(), "kind": "team_join_approved", "source": source})
        _upgrade(migration_database, "0091_team_application_notices")
        async with engine.begin() as conn:
            await conn.execute(insert, {"id": uuid4(), "kind": "team_join_requested", "source": source})
            assert await conn.scalar(text("SELECT count(*) FROM system_events WHERE source_id=:source"), {"source": source}) == 2
            for kind in ("team_join_requested", "team_join_rejected"):
                with pytest.raises(IntegrityError):
                    async with conn.begin_nested():
                        await conn.execute(insert, {"id": uuid4(), "kind": kind, "source": source})
        # A scoped release can apply notices independently; a subsequent main release
        # applies the deletion guards and merges the two revision histories.
        _upgrade(migration_database, "head")
        async with engine.begin() as conn:
            assert await conn.scalar(text("SELECT version_num FROM alembic_version")) == "0092_merge_team_notices_deletion"
            assert await conn.scalar(text("SELECT count(*) FROM system_events WHERE source_id=:source"), {"source": source}) == 2
    finally:
        await engine.dispose()
