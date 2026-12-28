from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from .test_personal_practice_migration import _upgrade, migration_database as migration_database


@pytest.mark.no_db
async def test_real_deletion_guards(migration_database):
    _upgrade(migration_database, "0090_deletion_guards")
    engine = create_async_engine(migration_database, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            assert (
                await conn.scalar(
                    text("""
                SELECT count(*) FROM pg_constraint
                WHERE conname = 'fk_submissions_contest' AND confrelid = 'contests'::regclass
            """)
                )
                == 1
            )
            uid = uuid4()
            await conn.execute(
                text("""
                INSERT INTO users(id,email,password,nickname)
                VALUES(:uid,'guard@example.invalid','fixture','fixture')
            """),
                {"uid": uid},
            )
            with pytest.raises(IntegrityError, match="missing problem target"):
                async with conn.begin_nested():
                    await conn.execute(
                        text("""
                        INSERT INTO reports(id,reporter_id,target_type,target_id,reason)
                        VALUES(:id,:uid,'problem',:pid,'fixture')
                    """),
                        {"id": uuid4(), "uid": uid, "pid": uuid4()},
                    )
    finally:
        await engine.dispose()
