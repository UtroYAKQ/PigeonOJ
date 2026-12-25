"""Real Alembic upgrade of legacy feature switches, using disposable PostgreSQL."""
from __future__ import annotations

import json
from pathlib import Path
from runpy import run_path
from uuid import uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from .test_personal_practice_migration import _upgrade, migration_database as migration_database

pytestmark = pytest.mark.no_db
PREVIOUS_REVISION = "0084_access_changes"
TARGET_REVISION = "0085_community_switch_keys"
MIGRATION = Path(__file__).resolve().parents[1] / "alembic/versions/0085_community_switch_keys.py"
KEY = "community.feature_switches"
DEFAULTS = {"plaza": True, "comments": True, "solutions": True}


async def _row(conn):
    return (
        await conn.execute(text("""
            SELECT *, ctid::text AS tuple_position
            FROM system_configs WHERE category = 'community' AND config_key = :key
        """), {"key": KEY})
    ).mappings().one()


async def _others(conn):
    return (
        await conn.scalars(text("""
            SELECT to_jsonb(c) FROM system_configs c
            WHERE NOT (category = 'community' AND config_key = :key) ORDER BY id
        """), {"key": KEY})
    ).all()


def _apply_again(conn, direction: str):
    with Operations.context(MigrationContext.configure(conn)):
        run_path(str(MIGRATION))[direction]()


@pytest.mark.parametrize(("legacy", "expected"), [
    pytest.param(
        {"post": False, "comment": False, "solution": False, "other": {"keep": 1}},
        {"plaza": False, "comments": False, "solutions": False, "other": {"keep": 1}},
        id="legacy-false",
    ),
    pytest.param(
        {
            "plaza": False, "codes": True, "post": True,
            "comments": False, "comment": True, "solutions": True, "solution": False,
            "other": "preserved",
        },
        {"plaza": False, "comments": False, "solutions": True, "other": "preserved"},
        id="canonical-precedence",
    ),
    pytest.param(
        {"codes": False, "post": True},
        {**DEFAULTS, "plaza": False},
        id="historical-codes-precedence-and-defaults",
    ),
    pytest.param(
        {"plaza": False, "comments": True, "solutions": False},
        {"plaza": False, "comments": True, "solutions": False},
        id="canonical-no-update",
    ),
    pytest.param([], DEFAULTS, id="malformed-old-config-keeps-default-effective-state"),
])
async def test_community_switch_upgrade(migration_database, legacy, expected):
    _upgrade(migration_database, PREVIOUS_REVISION)
    engine = create_async_engine(migration_database, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            user_id = uuid4()
            await conn.execute(text("""
                INSERT INTO users (id, email, password, nickname)
                VALUES (:id, 'migration-owner@example.invalid', 'unused', 'Migration')
            """), {"id": user_id})
            await conn.execute(text("""
                UPDATE system_configs
                SET config_value = CAST(:legacy AS jsonb), updated_by = :user_id,
                    updated_at = '2026-01-01T00:00:00Z'::timestamptz
                WHERE category = 'community' AND config_key = :key
            """), {"key": KEY, "legacy": json.dumps(legacy), "user_id": user_id})
            # Same key in another category and another key in community must not change.
            for category, key in (("team", KEY), ("community", "community.other")):
                await conn.execute(text("""
                    INSERT INTO system_configs (id, category, config_key, config_value, description)
                    VALUES (:id, :category, :key, '{"post": false}'::jsonb, 'unrelated')
                """), {"id": uuid4(), "category": category, "key": key})
            before = dict(await _row(conn))
            before_others = await _others(conn)
            before_value = before.pop("config_value")
            before_tuple = before.pop("tuple_position")

        _upgrade(migration_database, TARGET_REVISION)
        async with engine.begin() as conn:
            assert await conn.scalar(text("SELECT version_num FROM alembic_version")) == TARGET_REVISION
            after = dict(await _row(conn))
            assert after.pop("config_value") == expected
            after_tuple = after.pop("tuple_position")
            assert after == before
            assert await _others(conn) == before_others
            if before_value == expected:
                assert after_tuple == before_tuple  # already canonical: no physical update
            # A repeat of the migration is a no-op; the downgrade deliberately
            # leaves canonical keys for the already-compatible prior reader.
            for direction in ("upgrade", "downgrade", "upgrade"):
                await conn.run_sync(_apply_again, direction)
                current = await _row(conn)
                assert current["config_value"] == expected
                assert current["tuple_position"] == after_tuple
            assert await _others(conn) == before_others
    finally:
        await engine.dispose()


async def test_fresh_install_has_canonical_community_switches(migration_database):
    _upgrade(migration_database, TARGET_REVISION)
    engine = create_async_engine(migration_database, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            assert (await _row(conn))["config_value"] == DEFAULTS
    finally:
        await engine.dispose()
