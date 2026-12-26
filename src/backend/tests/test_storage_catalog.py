"""Persisted, transactionally maintained catalog: isolated PostgreSQL, synthetic data."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.database import SessionLocal
from app.models.community import PlazaPost
from app.models.problem import Problem, TestCase as Case
from app.models.user import User
from app.services.storage_backfill import add_configured_origins, backfill_reference_page
from .test_personal_practice_migration import _upgrade, migration_database  # noqa: F401

A = "blobs/public/" + "a" * 64
B = "blobs/public/" + "b" * 64
J = "blobs/private/" + "c" * 64
INBOX = "blobs/inbox/" + "d" * 64
URL = "/api/v1/files/"
ALL = text("SELECT object_key,source_type,source_id FROM storage_references ORDER BY 1,2,3")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (f"![pic]({URL}{A}?w=96#img)", A),
        (f"![pic](https://oj.example{URL}{A})", A),
        (f"![pic](//oj.example{URL}{A})", A),
        (f"https://unknown.example{URL}{A}", None),
        (f"![pic](https://not-oj.example/other?src={URL}{A})", None),
        (f"![pic](https://oj.example.other{URL}{A})", None),
        (f"![pic](https://oj.example@external.example{URL}{A})", None),
        (f'<img src="{URL}{A}@w96.webp">', A),
        ("![pic](/api/v1/files/" + A.replace("/", "%2F") + ")", A),
        (f"![pic]({URL}{J})", None),
        (f"![pic]({URL}{INBOX})", None),
        (f"{URL}{A}extra", None),
    ],
)
async def test_text_projects_only_owned_public_links(value, expected):
    async with SessionLocal() as db:
        keys = list(
            await db.scalars(
                text("SELECT storage_v1_keys(:input,'public',ARRAY['https://oj.example'])"), {"input": value}
            )
        )
        assert keys == ([expected] if expected else [])


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("/" + J + "/", J),
        ("https://legacy.invalid/api/v1/files/" + J.replace("/", "%2F") + "?k=1", J),
        (INBOX, INBOX),
    ],
)
async def test_typed_object_field_refs_follow_bucket_reader(raw, expected):
    async with SessionLocal() as db:
        assert await db.scalar(text("SELECT storage_v1_keys(:raw,'stored','{}')"), {"raw": raw}) == expected


async def test_markdown_diff_dedup_delete_and_rollback():
    async with SessionLocal() as db:
        user = (await db.scalars(select(User).limit(1))).one()
        post = PlazaPost(id=uuid4(), user_id=user.id, title="catalog", description=f"![a]({URL}{A}) ![b]({URL}{A})")
        db.add(post)
        await db.flush()
        assert (await db.execute(ALL)).all() == [(A, "plaza_posts", post.id)]
        user.avatar_url = URL + A
        await db.commit()
        await db.execute(
            text("UPDATE plaza_posts SET description=:body WHERE id=:id"), {"id": post.id, "body": URL + B}
        )
        assert (await db.execute(ALL)).all() == [(A, "users", user.id), (B, "plaza_posts", post.id)]
        pid, uid = post.id, user.id
        await db.rollback()
        assert (await db.execute(ALL)).all() == [(A, "plaza_posts", pid), (A, "users", uid)]
        await db.delete(post)
        await db.flush()
        assert (await db.execute(ALL)).all() == [(A, "users", uid)]


async def test_structured_live_staged_and_historical_references():
    async with SessionLocal.begin() as db:
        user_id = (await db.scalars(select(User.id).limit(1))).one()
        problem = Problem(
            id=uuid4(),
            owner_id=user_id,
            title="catalog",
            description="test",
            spj_oss_id=J,
            pending_spj_oss_id=J,
            sqlite_standards={"x": {"key": J}},
            pending_sqlite_standards={"x": {"key": J}},
            samples=[{"explanation": "![x](" + URL + A + ")"}],
        )
        db.add(problem)
        await db.flush()
        case = Case(
            id=uuid4(),
            problem_id=problem.id,
            input_oss_id=J,
            expected_output_oss_id=J,
            updated_at=datetime.now(UTC) - timedelta(days=365),
        )
        db.add(case)
        await db.flush()
        assert problem.active_case_ids == [] and problem.pending_case_ids is None
        assert (await db.execute(ALL)).all() == [
            (J, "problems", problem.id),
            (J, "test_cases", case.id),
            (A, "problems", problem.id),
        ]
        problem.spj_oss_id = problem.pending_spj_oss_id = None
        problem.sqlite_standards = problem.pending_sqlite_standards = None
        await db.flush()
        assert (await db.execute(ALL)).all() == [(J, "test_cases", case.id), (A, "problems", problem.id)]


async def test_tombstone_blocks_stale_new_reference_no_resurrection():
    async with SessionLocal.begin() as db:
        await db.execute(
            text("INSERT INTO storage_objects(object_key,base_key,kind,state) VALUES(:k,:k,'public','deleted')"),
            {"k": A},
        )
        with pytest.raises(IntegrityError, match="no longer available"):
            async with db.begin_nested():
                await db.execute(text("UPDATE users SET avatar_url=:value"), {"value": URL + A})
        assert not (await db.execute(ALL)).all()


async def test_origin_expansion_resets_completeness_and_rebuilds_refs():
    async with SessionLocal.begin() as db:
        u = (await db.scalars(select(User).limit(1))).one()
        u.avatar_url = "https://old-oj.example" + URL + A
        await db.flush()
        assert not (await db.execute(ALL)).all()
        assert await add_configured_origins(db, ["https://old-oj.example"])
        assert not await db.scalar(text("SELECT references_complete FROM storage_catalog_state"))
    for _ in range(40):
        async with SessionLocal.begin() as db:
            if await backfill_reference_page(db, limit=5):
                break
    else:
        pytest.fail("backfill did not reach last table")
    async with SessionLocal() as db:
        assert (await db.execute(ALL)).all() == [(A, "users", u.id)]
        assert set(await db.scalar(text("SELECT owned_origins FROM storage_catalog_state"))) == {
            "https://oj.example",
            "https://old-oj.example",
        }


@pytest.mark.no_db
async def test_real_0088_backfill_preserves_old_case_and_competing_edits(migration_database):  # noqa: F811
    _upgrade(migration_database, "0087_inbox_reply_idempotency")
    eng = create_async_engine(migration_database, poolclass=NullPool)
    owner, problem, case = uuid4(), uuid4(), uuid4()
    try:
        async with eng.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO users(id,email,password,nickname,avatar_url) VALUES(:id,'test@oj.example','fixture','fixture',:url)"
                ),
                {"id": owner, "url": URL + A},
            )
            await conn.execute(
                text("INSERT INTO problems(id,title,description,owner_id) VALUES(:id,'fixture','test',:owner)"),
                {"id": problem, "owner": owner},
            )
            await conn.execute(
                text(
                    "INSERT INTO test_cases(id,problem_id,input_oss_id,updated_at) VALUES(:id,:p,:k,now()-interval '1 year')"
                ),
                {"id": case, "p": problem, "k": J},
            )
        _upgrade(migration_database, "0088_storage_catalog")
        async with AsyncSession(eng) as db, db.begin():
            assert not await db.scalar(text("SELECT references_complete FROM storage_catalog_state"))
            assert not await backfill_reference_page(db, limit=1)
            await db.execute(text("UPDATE users SET avatar_url=:url WHERE id=:id"), {"id": owner, "url": URL + B})
        for _ in range(100):
            async with AsyncSession(eng) as db, db.begin():
                if await backfill_reference_page(db, limit=5):
                    break
        async with AsyncSession(eng) as db:
            assert await db.scalar(text("SELECT references_complete FROM storage_catalog_state"))
            assert (await db.execute(ALL)).all() == [(J, "test_cases", case), (B, "users", owner)]
            assert await db.scalar(text("SELECT count(*) FROM test_cases WHERE id=:id"), {"id": case}) == 1
    finally:
        await eng.dispose()


async def test_index_addition_after_concurrent_tombstone_fails_closed():
    """A source write waiting on the same family lock sees the committed tombstone."""
    import asyncio

    async with SessionLocal.begin() as db:
        await db.execute(
            text("INSERT INTO storage_objects(object_key,base_key,kind,state) VALUES(:key,:key,'private','present')"),
            {"key": J},
        )
        user = (await db.scalars(select(User.id).limit(1))).one()
        p = Problem(owner_id=user, title="fixture", description="no files")
        db.add(p)
        await db.flush()
        pid = p.id
    starts = asyncio.Event()

    async def write_source():
        async with SessionLocal.begin() as db:
            starts.set()
            await db.execute(text("UPDATE problems SET spj_oss_id=:key WHERE id=:pid"), {"key": J, "pid": pid})

    async with SessionLocal.begin() as lifecycle:
        await lifecycle.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k,0))"), {"k": J})
        await lifecycle.execute(text("UPDATE storage_objects SET state='deleting' WHERE object_key=:k"), {"k": J})
        task = asyncio.create_task(write_source())
        await starts.wait()
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(asyncio.shield(task), 0.15)
    with pytest.raises(IntegrityError, match="no longer available"):
        await asyncio.wait_for(task, 5)
    async with SessionLocal() as db:
        assert (await db.execute(ALL)).all() == []
        assert await db.scalar(text("SELECT spj_oss_id FROM problems WHERE id=:pid"), {"pid": pid}) is None
