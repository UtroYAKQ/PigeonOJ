"""Real PostgreSQL migrations: language settings survive consolidation and rollback."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from .test_personal_practice_migration import (
    BACKEND_ROOT,
    _upgrade,
    migration_database as migration_database,
)

pytestmark = pytest.mark.no_db
PREVIOUS_REVISION = "0085_community_switch_keys"
TARGET_REVISION = "0086_sandbox_languages"


async def _legacy_values(conn):
    return await conn.scalar(text("""
        SELECT COALESCE(jsonb_object_agg(language, to_jsonb(s) - 'language'), '{}'::jsonb)
        FROM sandbox_configs s
    """))


def _canonical_timestamps(values):
    # PostgreSQL's to_jsonb(timestamptz) uses the session time zone. Compare
    # aware timestamps by instant, including when the admin wrote a UTC offset.
    return {
        name: {
            **config,
            "created_at": datetime.fromisoformat(config["created_at"]),
            "updated_at": datetime.fromisoformat(config["updated_at"]),
        }
        for name, config in values.items()
    }


async def _config(conn):
    return (await conn.execute(text("""
        SELECT * FROM system_configs WHERE category = 'sandbox' AND config_key = 'sandbox.languages'
    """))).mappings().one()


async def _others(conn):
    return (await conn.scalars(text("""
        SELECT to_jsonb(c) FROM system_configs c
        WHERE NOT (category = 'sandbox' AND config_key = 'sandbox.languages') ORDER BY id
    """))).all()


def _migrate(url, command, revision):
    return subprocess.run(
        [sys.executable, '-m', 'alembic', command, revision],
        cwd=BACKEND_ROOT,
        env={
            **os.environ,
            'DATABASE_URL': url.render_as_string(hide_password=False),
            'ENVIRONMENT': 'development',
        },
        capture_output=True, text=True, timeout=120,
    )


@pytest.mark.parametrize('empty', [False, True])
async def test_language_configuration_roundtrip(migration_database, empty):
    _upgrade(migration_database, PREVIOUS_REVISION)
    engine = create_async_engine(migration_database, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            if empty:
                await conn.execute(text('DELETE FROM sandbox_configs'))
            else:
                # Change every editable and optional legacy value, and preserve an
                # unrecognized disabled language rather than reverting to seed data.
                await conn.execute(text("""
                    UPDATE sandbox_configs SET
                        cpu_limit=14, time_ratio=2.125, memory_ratio=3.5, memory_min_mb=91,
                        process_limit=7, filesystem_readonly=false, output_limit_kb=993,
                        disk_quota_mb=88, cpu_cores=2, network_enabled=true, is_enabled=false,
                        created_at='2024-01-02T09:10:11.123456+08:00',
                        updated_at='2024-01-03T12:13:14.654321+08:00'
                    WHERE language='cpp17'
                """))
                await conn.execute(text("""
                    INSERT INTO sandbox_configs
                        (id, language, is_enabled, created_at, updated_at)
                    VALUES (:id, 'retired-runtime', false, '2023-03-01T01:00:00Z', '2026-11-30T00:00:00Z')
                """), {'id': uuid4()})
            legacy = await _legacy_values(conn)
            latest = await conn.scalar(text('SELECT max(updated_at) FROM sandbox_configs'))
            other_rows = await _others(conn)
        _upgrade(migration_database, TARGET_REVISION)
        async with engine.begin() as conn:
            assert await conn.scalar(text('SELECT version_num FROM alembic_version')) == TARGET_REVISION
            assert await conn.scalar(text("SELECT to_regclass('sandbox_configs')")) is None
            config = await _config(conn)
            assert _canonical_timestamps(config['config_value']) == _canonical_timestamps(legacy)
            assert config['updated_by'] is None
            assert config['description'] == '语言执行环境配置'
            assert config['updated_at'] is not None
            if not empty:
                assert config['updated_at'] == latest
                # Emulate an admin changing ratios after migration. No downgrades
                # should re-seed the legacy ratios or revert per-language metadata.
                changed = legacy['cpp17'] | {
                    'time_ratio': 7.25,
                    'memory_ratio': 4.75,
                    'updated_at': '2026-12-01T00:00:00.222222+00:00',
                }
                user_id = uuid4()
                await conn.execute(text("""
                    INSERT INTO users (id, email, password, nickname)
                    VALUES (:id, 'migration-owner@example.invalid', 'unused', 'Migration')
                """), {'id': user_id})
                await conn.execute(text("""
                    UPDATE system_configs SET
                        config_value = jsonb_set(config_value, '{cpp17}', CAST(:changed AS jsonb)),
                        updated_at = '2026-12-01T00:00:00.222222+00:00', updated_by = :id
                    WHERE category='sandbox' AND config_key='sandbox.languages'
                """), {'id': user_id, 'changed': json.dumps(changed)})
                legacy['cpp17'] = changed
            assert await _others(conn) == other_rows
        result = _migrate(migration_database, 'downgrade', PREVIOUS_REVISION)
        assert result.returncode == 0, result.stderr
        async with engine.begin() as conn:
            assert await conn.scalar(text('SELECT version_num FROM alembic_version')) == PREVIOUS_REVISION
            assert _canonical_timestamps(await _legacy_values(conn)) == _canonical_timestamps(legacy)
            assert await conn.scalar(text("""
                SELECT count(*) FROM system_configs
                WHERE category='sandbox' AND config_key='sandbox.languages'
            """)) == 0
            assert await _others(conn) == other_rows
        # Re-upgrade also restores exactly the current legacy state.
        _upgrade(migration_database, TARGET_REVISION)
        async with engine.begin() as conn:
            assert _canonical_timestamps((await _config(conn))['config_value']) == _canonical_timestamps(legacy)
    finally:
        await engine.dispose()


async def test_fresh_install_migrates_seeded_runtimes(migration_database):
    _upgrade(migration_database, TARGET_REVISION)
    engine = create_async_engine(migration_database, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            config = await _config(conn)
            assert config['updated_by'] is None
            values = config['config_value']
            assert set(values) == {'cpp17', 'python3.12', 'java21', 'sqlite', 'php8.3'}
            assert {k: (v['time_ratio'], v['memory_ratio']) for k, v in values.items()} == {
                'cpp17': (1, 1), 'python3.12': (3, 2), 'java21': (2, 2),
                'sqlite': (1, 1), 'php8.3': (2, 2),
            }
            assert all(v['filesystem_readonly'] and not v['network_enabled'] for v in values.values())
            assert all(v['is_enabled'] and v['id'] and v['created_at'] for v in values.values())
            assert await conn.scalar(text("SELECT to_regclass('sandbox_configs')")) is None
    finally:
        await engine.dispose()


async def test_upgrade_refuses_conflicting_config_without_erasing_data(migration_database):
    _upgrade(migration_database, PREVIOUS_REVISION)
    engine = create_async_engine(migration_database, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            legacy = await _legacy_values(conn)
            await conn.execute(text("""
                INSERT INTO system_configs (id, category, config_key, config_value)
                VALUES (:id, 'sandbox', 'sandbox.languages', '{}'::jsonb)
            """), {'id': uuid4()})
            existing = dict(await _config(conn))
        result = _migrate(migration_database, 'upgrade', TARGET_REVISION)
        assert result.returncode != 0
        assert 'uq_system_configs_category_key' in result.stderr
        async with engine.begin() as conn:
            assert await conn.scalar(text('SELECT version_num FROM alembic_version')) == PREVIOUS_REVISION
            assert await _legacy_values(conn) == legacy
            assert dict(await _config(conn)) == existing
    finally:
        await engine.dispose()


@pytest.mark.parametrize('malformed', [None, [], {'cpp17': {}}, {'cpp17': None}])
async def test_downgrade_refuses_missing_or_invalid_config(migration_database, malformed):
    _upgrade(migration_database, TARGET_REVISION)
    engine = create_async_engine(migration_database, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            if malformed is None:
                await conn.execute(text("""
                    DELETE FROM system_configs WHERE category='sandbox' AND config_key='sandbox.languages'
                """))
            else:
                await conn.execute(text("""
                    UPDATE system_configs SET config_value=CAST(:value AS jsonb)
                    WHERE category='sandbox' AND config_key='sandbox.languages'
                """), {'value': json.dumps(malformed)})
        result = _migrate(migration_database, 'downgrade', PREVIOUS_REVISION)
        assert result.returncode != 0
        assert 'Malformed sandbox.languages' in result.stderr or 'query returned no rows' in result.stderr
        async with engine.begin() as conn:
            assert await conn.scalar(text('SELECT version_num FROM alembic_version')) == TARGET_REVISION
            assert await conn.scalar(text("SELECT to_regclass('sandbox_configs')")) is None
            if malformed is not None:
                assert (await _config(conn))['config_value'] == malformed
    finally:
        await engine.dispose()


@pytest.mark.parametrize('invalid_sql', [
    "language = ''", "time_ratio = 0", "time_ratio = 'NaN'::float8",
    "memory_ratio = 'Infinity'::float8", "memory_ratio = 101",
    "memory_min_mb = -1", "cpu_limit = -1", "output_limit_kb = -1",
    "updated_at = 'infinity'::timestamptz",
])
async def test_upgrade_rejects_out_of_contract_legacy_config(migration_database, invalid_sql):
    _upgrade(migration_database, PREVIOUS_REVISION)
    engine = create_async_engine(migration_database, poolclass=NullPool)
    try:
        async with engine.begin() as conn:
            # Fixed test cases only: SQL interpolated from the literal parametrization.
            await conn.execute(text(f"UPDATE sandbox_configs SET {invalid_sql} WHERE language='cpp17'"))
            legacy = await _legacy_values(conn)
        result = _migrate(migration_database, 'upgrade', TARGET_REVISION)
        assert result.returncode != 0
        assert 'Invalid legacy sandbox config for language' in result.stderr
        async with engine.begin() as conn:
            assert await conn.scalar(text('SELECT version_num FROM alembic_version')) == PREVIOUS_REVISION
            assert await _legacy_values(conn) == legacy
            assert await conn.scalar(text("""
                SELECT count(*) FROM system_configs
                WHERE category='sandbox' AND config_key='sandbox.languages'
            """)) == 0
    finally:
        await engine.dispose()
