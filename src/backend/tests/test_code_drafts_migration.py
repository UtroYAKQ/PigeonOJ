from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from .test_personal_practice_migration import _upgrade, migration_database as migration_database


@pytest.mark.no_db
async def test_real_0088_to_0089_cloud_drafts_is_additive(migration_database):
    _upgrade(migration_database, "0088_storage_catalog")
    eng = create_async_engine(migration_database, poolclass=NullPool)
    uid, pid = uuid4(), uuid4()
    try:
        async with eng.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO users(id,email,password,nickname) VALUES(:u,'draft@example.invalid','fixture','fixture')"
                ),
                {"u": uid},
            )
            await conn.execute(
                text("INSERT INTO problems(id,title,description,owner_id) VALUES(:p,'fixture','fixture',:u)"),
                {"p": pid, "u": uid},
            )
        _upgrade(migration_database, "0089_user_code_drafts")
        async with eng.begin() as conn:
            assert await conn.scalar(text("SELECT count(*) FROM problems WHERE id=:p"), {"p": pid}) == 1
            assert await conn.scalar(text("SELECT count(*) FROM user_code_drafts")) == 0
            insert = text("INSERT INTO user_code_drafts(user_id,problem_id,language,code) VALUES(:u,:p,:lang,:code)")
            await conn.execute(insert, {"u": uid, "p": pid, "lang": "cpp17", "code": "hello"})
            for values in (
                {"u": uid, "p": pid, "lang": "cpp17", "code": "duplicate"},
                {"u": uid, "p": pid, "lang": "invalid", "code": "invalid"},
                {"u": uid, "p": pid, "lang": "java21", "code": "x" * 65537},
            ):
                with pytest.raises(IntegrityError):
                    async with conn.begin_nested():
                        await conn.execute(insert, values)
            assert await conn.scalar(text("SELECT count(*) FROM user_code_drafts")) == 1
    finally:
        await eng.dispose()
