"""在独立 PostgreSQL 数据库验证真实 Alembic 0082–0084 升级（不使用 ORM 建表）。"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


# 不使用 conftest 的 ORM 建表及 Redis fixture，本测试自己创建并销毁数据库。
pytestmark = pytest.mark.no_db
BACKEND_ROOT = Path(__file__).resolve().parents[1]
PREVIOUS_REVISION = "0081_contest_invites"
TARGET_REVISION = "0082_personal_practice"
TITLE_SNAPSHOT_REVISION = "0083_problem_title_snapshots"


@pytest_asyncio.fixture
async def migration_database():
    if os.environ.get("RUN_MIGRATION_TESTS") != "1":
        pytest.skip("set RUN_MIGRATION_TESTS=1 with a disposable PostgreSQL server")

    # conftest 已要求 TEST_DATABASE_URL 指向 *_test。仅连接该测试服务，
    # 创建随机命名的新库，从不在原测试库执行迁移或删除原测试库。
    source = make_url(os.environ["TEST_DATABASE_URL"])
    name = f"pigeonoj_migration_{uuid4().hex}_test"
    url = source.set(database=name)
    admin = create_async_engine(source, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        async with admin.connect() as conn:
            await conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
            try:
                yield url
            finally:
                await conn.exec_driver_sql(f'DROP DATABASE "{name}"')
    finally:
        await admin.dispose()


def _upgrade(url, revision: str) -> None:
    """运行与生产相同的 Alembic CLI；独立进程避免已缓存的应用配置影响目标库。"""
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", revision],
        cwd=BACKEND_ROOT,
        env={
            **os.environ,
            "DATABASE_URL": url.render_as_string(hide_password=False),
            "ENVIRONMENT": "development",
        },
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr


_INSERT_SUBMISSION = text(
    """
    INSERT INTO submissions (
        id, user_id, problem_id, language, code, status, submit_type,
        context_type, context_org_id, context_team_id,
        contest_id, contest_phase, rule_type, verification_id, homework_id
    ) VALUES (
        :id, :user_id, :problem_id, 'cpp17', :code, 'accepted', :submit_type,
        :context_type, :context_org_id, :context_team_id,
        :contest_id, :contest_phase, :rule_type, :verification_id, :homework_id
    )
    """
)


def _submission(user_id, problem_id, **changes):
    return {
        "id": uuid4(),
        "user_id": user_id,
        "problem_id": problem_id,
        "code": "int main() {}",
        "submit_type": "practice",
        "context_type": "global",
        "context_org_id": None,
        "context_team_id": None,
        "contest_id": None,
        "contest_phase": None,
        "rule_type": None,
        "verification_id": None,
        "homework_id": None,
        **changes,
    }


async def _seed_history(conn):
    ids = {
        key: uuid4()
        for key in ("user", "global_problem", "org_problem", "org", "team", "contest", "verification", "homework")
    }
    statements = [
        """
        INSERT INTO users (id, email, password, nickname)
        VALUES (:user, 'migration@example.invalid', 'fixture', '迁移测试用户')
        """,
        "INSERT INTO organizations (id, name, created_by) VALUES (:org, '迁移组织', :user)",
        "INSERT INTO teams (id, name, creator_id, org_id) VALUES (:team, '迁移团队', :user, :org)",
        """
        INSERT INTO problems (id, title, description, owner_id, status, verified_at, visibility, org_id)
        VALUES
            (:global_problem, '全站题', 'fixture', :user, 'published', now(), 'public', NULL),
            (:org_problem, '组织题', 'fixture', :user, 'published', now(), 'org_visible', :org)
        """,
        """
        INSERT INTO contests (
            id, title, owner_id, rule_type, start_time, end_time, register_start_time, register_end_time
        ) VALUES (
            :contest, '比赛', :user, 'ACM', now() - interval '2 hours', now() - interval '1 hour',
            now() - interval '3 hours', now() - interval '2 hours'
        )
        """,
        "INSERT INTO problem_verifications (id, problem_id) VALUES (:verification, :global_problem)",
        """
        INSERT INTO homeworks (id, team_id, creator_id, title, instructions, starts_at, due_at, show_editorial, allow_late)
        VALUES (:homework, :team, :user, '作业', '', now(), now() + interval '1 hour', false, false)
        """,
    ]
    for sql in statements:
        await conn.execute(text(sql), ids)

    user, global_problem, org_problem = ids["user"], ids["global_problem"], ids["org_problem"]
    org, team = ids["org"], ids["team"]
    rows = [
        _submission(user, global_problem),
        _submission(user, org_problem, context_type="org", context_org_id=org),
        _submission(user, org_problem, context_type="team", context_org_id=org, context_team_id=team),
        *[
            _submission(
                user, global_problem, submit_type="contest", contest_id=ids["contest"],
                contest_phase=phase, rule_type="ACM",
            )
            for phase in ("pre", "official", "post")
        ],
        _submission(user, global_problem, submit_type="verify", verification_id=ids["verification"]),
        _submission(
            user, org_problem, context_type="team", context_org_id=org, context_team_id=team,
            submit_type="homework", homework_id=ids["homework"],
        ),
    ]
    await conn.execute(_INSERT_SUBMISSION, rows)
    return ids


async def _snapshot(conn):
    return (await conn.scalars(text("SELECT to_jsonb(s) FROM submissions s ORDER BY id"))).all()


async def _reject(conn, row, *constraints):
    with pytest.raises(IntegrityError) as exc:
        async with conn.begin_nested():
            await conn.execute(_INSERT_SUBMISSION, row)
    assert exc.value.orig.sqlstate == "23514"  # CHECK violation，不是缺少 FK 或错误 SQL。
    assert exc.value.orig.__cause__.constraint_name in constraints


async def test_personal_practice_upgrade(migration_database):
    _upgrade(migration_database, PREVIOUS_REVISION)
    engine = create_async_engine(migration_database, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            ids = await _seed_history(conn)
            before = await _snapshot(conn)
            assert len(before) == 8
            user, problem = ids["user"], ids["global_problem"]
            await _reject(
                conn, _submission(user, problem, context_type="personal"), "ck_submissions_context",
            )

        _upgrade(migration_database, TARGET_REVISION)
        async with engine.begin() as conn:
            assert (await conn.scalar(text("SELECT version_num FROM alembic_version"))) == TARGET_REVISION
            assert await _snapshot(conn) == before

            valid = _submission(user, problem, context_type="personal")
            await conn.execute(_INSERT_SUBMISSION, valid)
            row = (await conn.execute(
                text("SELECT context_type, submit_type FROM submissions WHERE id = :id"), {"id": valid["id"]},
            )).one()
            assert row == ("personal", "practice")

            # 每项不合法的新 personal 记录都由真正的 PostgreSQL CHECK 拒绝。
            for changes in (
                {"context_org_id": ids["org"]},
                {"context_team_id": ids["team"]},
                {"contest_id": ids["contest"]},
                {"verification_id": ids["verification"]},
                {"submit_type": "contest", "contest_phase": "official"},
            ):
                await _reject(
                    conn, _submission(user, problem, context_type="personal", **changes), "ck_submissions_context",
                )
            await _reject(
                conn, _submission(user, problem, context_type="personal", homework_id=ids["homework"]),
                "ck_submissions_context", "ck_submission_homework",
            )

            # 放宽 personal 不能破坏原有来源约束。
            for changes in (
                {"context_type": "global", "context_team_id": ids["team"]},
                {"context_type": "org"},
                {"context_type": "team"},
            ):
                await _reject(conn, _submission(user, problem, **changes), "ck_submissions_context")

            after = await _snapshot(conn)
            assert len(after) == len(before) + 1
            assert [r for r in after if r["context_type"] != "personal"] == before
    finally:
        await engine.dispose()


async def test_problem_title_snapshot_upgrade(migration_database):
    _upgrade(migration_database, TARGET_REVISION)
    engine = create_async_engine(migration_database, poolclass=NullPool)
    user, author, public, private = (uuid4() for _ in range(4))
    params = {"user": user, "author": author, "public": public, "private": private}
    try:
        async with engine.begin() as conn:
            await conn.execute(text("""
                INSERT INTO users (id, email, password, nickname)
                VALUES (:user, 'history@example.invalid', 'fixture', '旧记录用户'),
                       (:author, 'author@example.invalid', 'fixture', '作者')
            """), params)
            await conn.execute(text("""
                INSERT INTO problems (id, title, description, owner_id, status, verified_at, visibility)
                VALUES (:public, '公开旧题名', 'fixture', :author, 'published', now(), 'public'),
                       (:private, '不可读私有题名', 'fixture', :author, 'published', now(), 'private')
            """), params)
            # 存在旧提交或收藏本身不能证明迁移时仍有读取私有题的权限。
            cases = [(user, public, "公开旧题名"), (user, private, None),
                     (author, private, "不可读私有题名")]
            await conn.execute(_INSERT_SUBMISSION, [
                _submission(uid, pid, code=f"legacy {n}", context_type="personal")
                for n, (uid, pid, _) in enumerate(cases)
            ])
            await conn.execute(text("""
                INSERT INTO user_problem_bookmarks (id, user_id, problem_id)
                VALUES (:id, :user_id, :problem_id)
            """), [
                {"id": uuid4(), "user_id": uid, "problem_id": pid} for uid, pid, _ in cases
            ])
            old_submissions = await _snapshot(conn)
            old_bookmarks = (await conn.scalars(
                text("SELECT to_jsonb(b) FROM user_problem_bookmarks b ORDER BY id")
            )).all()

        _upgrade(migration_database, TITLE_SNAPSHOT_REVISION)
        async with engine.begin() as conn:
            assert (await conn.scalar(text("SELECT version_num FROM alembic_version"))) == TITLE_SNAPSHOT_REVISION
            expected = {(uid, pid): title for uid, pid, title in cases}

            async def titles(table):
                # Both table names are fixed below; no external identifiers are interpolated.
                rows = (await conn.execute(text(
                    f"SELECT user_id, problem_id, problem_title_snapshot FROM {table}"
                ))).all()
                return {(uid, pid): title for uid, pid, title in rows}

            assert await titles("submissions") == expected
            assert await titles("user_problem_bookmarks") == expected
            assert [dict((k, v) for k, v in row.items() if k != "problem_title_snapshot")
                    for row in await _snapshot(conn)] == old_submissions
            assert (await conn.scalars(text("""
                SELECT to_jsonb(b) - 'problem_title_snapshot'
                FROM user_problem_bookmarks b ORDER BY id
            """))).all() == old_bookmarks

            # 迁移后题名及可见性变化不应自动覆盖已保存值或补写原 NULL。
            await conn.execute(text("""
                UPDATE problems SET title = '迁移后新题名', visibility = 'public'
                WHERE id IN (:public, :private)
            """), params)
            assert await titles("submissions") == expected
            assert await titles("user_problem_bookmarks") == expected
    finally:
        await engine.dispose()


async def test_scoped_grants_and_transactional_audit(migration_database):
    _upgrade(migration_database, "0084_access_changes")
    engine = create_async_engine(migration_database, poolclass=NullPool)
    grant = text("""
        INSERT INTO user_roles (id, user_id, role_id, scope, object_id)
        SELECT :id, :user, id, :scope, :target FROM roles WHERE code = :code
    """)
    try:
        async with engine.begin() as conn:
            ids = await _seed_history(conn)
            actor = ids["user"]
            await conn.execute(text("SELECT set_config('pigeon.actor', :actor, true)"), {"actor": str(actor)})
            async def assign(code, scope, target):
                await conn.execute(grant, dict(id=uuid4(), user=actor, scope=scope, target=target, code=code))

            await assign("user", "global", None)
            await assign("org_member", "org", ids["org"])
            await assign("team_admin", "team", ids["team"])
            for args in [
                ("admin", "global", None), ("admin", "global", actor),
                ("org_admin", "org", None), ("org_admin", "team", ids["team"]),
                ("team_member", "team", uuid4()),
            ]:
                with pytest.raises(IntegrityError):
                    async with conn.begin_nested():
                        await assign(*args)
            async with conn.begin_nested() as savepoint:
                await assign("org_admin", "org", ids["org"])
                await savepoint.rollback()
            await conn.execute(text("DELETE FROM user_roles WHERE scope = 'org'"))
            await conn.execute(text("UPDATE problems SET status = 'archived' WHERE id = :org_problem"), ids)
            events = (await conn.execute(text("""
                SELECT * FROM access_changes WHERE actor_id = :actor ORDER BY id
            """), {"actor": actor})).mappings().all()
            assert [e["operation"] for e in events] == ["INSERT"] * 3 + ["DELETE", "UPDATE"]
            assert events[3]["before_state"] == events[1]["after_state"]
            assert events[4]["before_state"]["status"] == "published"
            assert events[4]["after_state"]["status"] == "archived"
            assert set(events[4]["after_state"]) == {"org_id", "status", "visibility"}
    finally:
        await engine.dispose()
