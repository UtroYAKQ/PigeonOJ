"""Real PG/Redis regression tests for shared config snapshots and commit ordering."""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from redis.asyncio import Redis
from redis.exceptions import ConnectionError
from sqlalchemy.exc import IntegrityError

from app import app
from app.core import config_cache
from app.core.database import SessionLocal
from app.core.exceptions import APIError, SYSTEM_UPSTREAM_FAILURE
from app.core.redis import get_redis
from app.models.system_config import SystemConfig
from app.repositories.system_config import ConfigRepository
from app.services.system_config import ConfigService, get_site_public_configs
from app.settings.config import get_settings

SITE_CACHE_KEY = config_cache._CONFIG_CACHE_PREFIX + "site"
SANDBOX_CACHE_KEY = config_cache._CONFIG_CACHE_PREFIX + "sandbox"


async def _set_value(db, category, key, value):
    row = await ConfigRepository(db).get_for_update(category, key)
    assert row is not None
    config_cache.schedule_config_cache_sync(db, category)
    row.config_value = value
    await db.flush()


async def _read(category, key):
    async with SessionLocal() as db:
        values = await ConfigService(db).get_category_configs(category)
        return values[key]


async def test_shared_cache_and_detached_json_values(monkeypatch):
    async with SessionLocal() as db:
        await _set_value(db, "community", "community.feature_switches", {"plaza": True})
        await config_cache.commit_config_writes(db, ConfigRepository(db).values_by_categories)
        value = await ConfigService(db).get_value("community", "community.feature_switches", {})
        value["plaza"] = False
    independent_client = Redis.from_url(get_settings().redis_url, decode_responses=True)

    async def unexpected_db_read(*args, **kwargs):
        pytest.fail("warm Redis snapshot must not query PostgreSQL")

    monkeypatch.setattr(ConfigRepository, "values_by_category", unexpected_db_read)
    monkeypatch.setattr(config_cache, "get_redis", lambda: independent_client)
    try:
        assert await _read("community", "community.feature_switches") == {"plaza": True}
        ttl = await independent_client.ttl(config_cache._CONFIG_CACHE_PREFIX + "community")
        assert 0 < ttl <= config_cache._CACHE_TTL_SECONDS
    finally:
        await independent_client.aclose()


async def test_missing_and_null_cache_values():
    async with SessionLocal() as db:
        await _set_value(db, "site", "site.name", None)
        await config_cache.commit_config_writes(db, ConfigRepository(db).values_by_categories)
        service = ConfigService(db)
        assert await service.get_value("site", "site.absent", 10) == 10
        assert await service.get_value("site", "site.absent", 20) == 20
        assert await service.get_value("site", "site.name", "default") is None


async def test_secret_never_published_in_shared_snapshot():
    async with SessionLocal() as db:
        await _set_value(db, "auth_email", "email.smtp.password", "stays-in-postgresql")
        await config_cache.commit_config_writes(db, ConfigRepository(db).values_by_categories)
        assert await ConfigService(db).get_value("auth_email", "email.verify_enabled", False)
        raw = await get_redis().get(config_cache._CONFIG_CACHE_PREFIX + "auth_email")
        assert "email.smtp.password" not in json.loads(raw)
        assert "stays-in-postgresql" not in raw
        smtp = await ConfigService(db).get_email_smtp_config()
        assert smtp.password == "stays-in-postgresql"
        assert await ConfigService(db).get_value("auth_email", "email.smtp.password", "") == smtp.password


async def test_commit_invalidates_but_failed_commit_does_not():
    assert await _read("site", "site.name") == "PigeonOJ"
    warm = await get_redis().get(SITE_CACHE_KEY)
    async with SessionLocal() as writer:
        await _set_value(writer, "site", "site.name", "not committed")
        assert await ConfigService(writer).get_value("site", "site.name", "") == "not committed"
        assert await _read("site", "site.name") == "PigeonOJ"
        # Real database uniqueness failure during commit.
        writer.add(SystemConfig(
            category="site", config_key="site.name", config_value="duplicate", description="duplicate",
        ))
        with pytest.raises(IntegrityError):
            await config_cache.commit_config_writes(writer, ConfigRepository(writer).values_by_categories)
        await writer.rollback()
    assert await get_redis().get(SITE_CACHE_KEY) == warm
    assert await _read("site", "site.name") == "PigeonOJ"
    async with SessionLocal() as writer:
        await _set_value(writer, "site", "site.name", "updated")
        await config_cache.commit_config_writes(writer, ConfigRepository(writer).values_by_categories)
    assert json.loads(await get_redis().get(SITE_CACHE_KEY))["site.name"] == "updated"
    assert await _read("site", "site.name") == "updated"


async def test_delayed_reader_cannot_republish_after_commit():
    started, release = asyncio.Event(), asyncio.Event()
    async with SessionLocal() as old_reader:
        service = ConfigService(old_reader)
        original = service.repo.values_by_category

        async def delayed(category):
            values = await original(category)
            started.set()
            await release.wait()
            return values

        service.repo.values_by_category = delayed
        old = asyncio.create_task(service.get_value("site", "site.name", ""))
        try:
            await asyncio.wait_for(started.wait(), 5)
            assert (await get_redis().get(SITE_CACHE_KEY)).startswith(config_cache._FILL_PREFIX)
            async with SessionLocal() as writer:
                await _set_value(writer, "site", "site.name", "after commit")
                await config_cache.commit_config_writes(writer, ConfigRepository(writer).values_by_categories)
            assert await _read("site", "site.name") == "after commit"
        finally:
            release.set()
            assert await asyncio.wait_for(old, 5) == "PigeonOJ"
        assert await _read("site", "site.name") == "after commit"


async def test_failed_synchronization_is_explicit_and_retry_repairs(monkeypatch):
    assert await _read("sandbox", "sandbox.judge_concurrency") == 32
    warm = await get_redis().get(SANDBOX_CACHE_KEY)

    def disconnected():
        raise ConnectionError("simulated Redis outage")

    async with SessionLocal() as writer:
        await _set_value(writer, "sandbox", "sandbox.judge_concurrency", 17)
        with monkeypatch.context() as patch:
            patch.setattr(config_cache, "get_redis", disconnected)
            with pytest.raises(APIError) as exc:
                await config_cache.commit_config_writes(writer, ConfigRepository(writer).values_by_categories)
            assert exc.value.http_status == 503
            assert exc.value.code == SYSTEM_UPSTREAM_FAILURE
            assert await _read("sandbox", "sandbox.judge_concurrency") == 17
    # Recovery may expose the previous cache until TTL expiry or an explicit retry.
    assert await get_redis().get(SANDBOX_CACHE_KEY) == warm
    assert 0 < await get_redis().ttl(SANDBOX_CACHE_KEY) <= config_cache._CACHE_TTL_SECONDS
    async with SessionLocal() as retry:
        config_cache.schedule_config_cache_sync(retry, "sandbox")
        await config_cache.commit_config_writes(retry, ConfigRepository(retry).values_by_categories)
    assert json.loads(await get_redis().get(SANDBOX_CACHE_KEY))["sandbox.judge_concurrency"] == 17
    assert await _read("sandbox", "sandbox.judge_concurrency") == 17


async def test_concurrent_delayed_writer_cannot_overwrite_later_commit():
    started, release = asyncio.Event(), asyncio.Event()
    async with SessionLocal() as first:
        await _set_value(first, "site", "site.name", "first writer")
        repo = ConfigRepository(first)
        reads = 0

        async def delayed(categories):
            nonlocal reads
            reads += 1
            values = await repo.values_by_categories(categories)
            if reads == 1:
                started.set()
                await release.wait()
            return values

        task = asyncio.create_task(config_cache.commit_config_writes(first, delayed))
        try:
            await asyncio.wait_for(started.wait(), 2)
            assert (await get_redis().get(SITE_CACHE_KEY)).startswith(config_cache._WRITE_PREFIX)
            # A reader touching the write marker must not replace it.
            assert await _read("site", "site.name") == "first writer"
            assert (await get_redis().get(SITE_CACHE_KEY)).startswith(config_cache._WRITE_PREFIX)
            async with SessionLocal() as latest:
                await _set_value(latest, "site", "site.name", "latest writer")
                await config_cache.commit_config_writes(latest, ConfigRepository(latest).values_by_categories)
            assert await _read("site", "site.name") == "latest writer"
        finally:
            release.set()
            await asyncio.wait_for(task, 3)
        assert reads == 2
        assert json.loads(await get_redis().get(SITE_CACHE_KEY))["site.name"] == "latest writer"


async def test_publication_timeout_is_partial_success(monkeypatch):
    async with SessionLocal() as writer:
        await _set_value(writer, "site", "site.name", "committed despite timeout")
        async def hung(_):
            await asyncio.Event().wait()
        monkeypatch.setattr(config_cache, "_WRITE_TIMEOUT_SECONDS", 0.05)
        with pytest.raises(APIError) as exc:
            await config_cache.commit_config_writes(writer, hung)
        assert exc.value.http_status == 503
        # The marker is not a usable snapshot; readers fall back to SQL.
        assert (await get_redis().get(SITE_CACHE_KEY)).startswith(config_cache._WRITE_PREFIX)
        assert await _read("site", "site.name") == "committed despite timeout"


async def test_redis_unavailable_or_malformed_snapshot(monkeypatch):
    await get_redis().set(SITE_CACHE_KEY, "invalid-json", ex=30)
    assert await _read("site", "site.name") == "PigeonOJ"
    assert json.loads(await get_redis().get(SITE_CACHE_KEY))["site.name"] == "PigeonOJ"

    def disconnected():
        raise ConnectionError("simulated Redis outage")

    monkeypatch.setattr(config_cache, "get_redis", disconnected)
    assert await _read("site", "site.name") == "PigeonOJ"


async def test_config_put_committed_before_response_start(client, admin_headers):
    rows = (await client.get("/api/v1/admin/configs?category=site", headers=admin_headers)).json()["data"]
    row = next(r for r in rows if r["config_key"] == "site.name")
    assert await _read("site", "site.name") == "PigeonOJ"
    checked = False

    async def wrapped(scope, receive, send):
        async def checked_send(message):
            nonlocal checked
            if message["type"] == "http.response.start":
                assert message["status"] == 200
                async with SessionLocal() as db:
                    assert (await get_site_public_configs(db)).name == "visible before HTTP success"
                checked = True
            await send(message)
        await app(scope, receive, checked_send)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=wrapped), base_url="http://test") as api:
        response = await api.put(
            "/api/v1/admin/configs", headers=admin_headers,
            json={"items": [{"id": row["id"], "config_value": "visible before HTTP success"}]},
        )
    assert response.json()["code"] == 0
    assert checked


async def test_registration_and_email_code_policy_share_committed_config_snapshot(monkeypatch):
    async with SessionLocal() as writer:
        await _set_value(writer, "site", "site.register_enabled", False)
        await _set_value(writer, "auth_email", "email.verify_enabled", True)
        await _set_value(writer, "auth_email", "email.code.max_attempts", 3)
        await config_cache.commit_config_writes(writer, ConfigRepository(writer).values_by_categories)

    async def unexpected_db_read(*args, **kwargs):
        pytest.fail("warm registration policy must use shared Redis snapshots")

    monkeypatch.setattr(ConfigRepository, "values_by_category", unexpected_db_read)
    monkeypatch.setattr(ConfigRepository, "values_by_categories", unexpected_db_read)
    async with SessionLocal() as reader:
        service = ConfigService(reader)
        public = await get_site_public_configs(reader)
        actual = await service.get_registration_policy()
        assert public.register_enabled == actual.register_enabled is False
        assert public.email_verify_enabled == actual.email_verify_enabled is True
        assert (await service.get_email_code_policy()).max_attempts == 3


async def test_smtp_credentials_do_not_mix_old_cached_host_with_new_password():
    # Direct SQL maintenance without cache invalidation models Redis recovery
    # following a failed synchronization of SMTP settings.
    async with SessionLocal() as writer:
        await _set_value(writer, "auth_email", "email.smtp.host", "old.example.test")
        await config_cache.commit_config_writes(writer, ConfigRepository(writer).values_by_categories)
    async with SessionLocal() as writer:
        await _set_value(writer, "auth_email", "email.smtp.host", "new.example.test")
        await _set_value(writer, "auth_email", "email.smtp.password", "new-password")
        await writer.commit()
    async with SessionLocal() as reader:
        service = ConfigService(reader)
        assert await service.get_value("auth_email", "email.smtp.host", "") == "old.example.test"
        smtp = await service.get_email_smtp_config()
        assert smtp.host == "new.example.test"
        assert smtp.password == "new-password"


async def test_cache_lookup_query_budget(monkeypatch):
    """Cold category: one SQL; each independent warm session: one GET, zero SQL."""
    from sqlalchemy import event

    from app.core.database import engine

    sql = []
    redis_gets = []
    client = get_redis()
    get = client.get

    async def counted_get(key):
        redis_gets.append(key)
        return await get(key)

    def record(_conn, _cursor, statement, _params, _context, _many):
        if "from system_configs" in statement.lower():
            sql.append(statement)

    monkeypatch.setattr(client, "get", counted_get)
    await config_cache.invalidate_config_cache("sandbox")
    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        assert await _read("sandbox", "sandbox.judge_concurrency") == 32
        assert len(sql) == len(redis_gets) == 1
        sql.clear()
        redis_gets.clear()
        for _ in range(3):
            assert await _read("sandbox", "sandbox.judge_concurrency") == 32
        assert redis_gets == [SANDBOX_CACHE_KEY] * 3
        assert not sql
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)


async def test_registration_batch_reads_one_mget_and_full_sql_snapshot_on_partial_hit(monkeypatch):
    # Deliberately simulate an old cached site gate and missing verification
    # snapshot. Partial hits must never mix old-open site with new no-verify.
    await _read("site", "site.name")
    async with SessionLocal() as writer:
        await _set_value(writer, "site", "site.register_enabled", False)
        await _set_value(writer, "auth_email", "email.verify_enabled", False)
        await writer.commit()
    calls = []
    redis = get_redis()
    original_mget = redis.mget

    async def counted_mget(keys):
        calls.append(keys)
        return await original_mget(keys)

    monkeypatch.setattr(redis, "mget", counted_mget)
    async with SessionLocal() as reader:
        service = ConfigService(reader)
        original_load = service.repo.values_by_categories
        sql = []
        async def counted_load(categories):
            sql.append(categories)
            return await original_load(categories)
        service.repo.values_by_categories = counted_load
        registration = await service.get_registration_policy()
        assert registration.register_enabled is False
        assert registration.email_verify_enabled is False
        assert sql == [["site", "auth_email"]]
        assert calls == [[SITE_CACHE_KEY, config_cache._CONFIG_CACHE_PREFIX + "auth_email"]]
        # A second warm read uses the repaired full batch, too.
        registration = await service.get_registration_policy()
        assert not registration.register_enabled and not registration.email_verify_enabled
        assert len(sql) == 1

    # A normal successful save publishes both categories as one atomic batch.
    async with SessionLocal() as writer:
        config_cache.schedule_config_cache_sync(writer, "site")
        config_cache.schedule_config_cache_sync(writer, "auth_email")
        await config_cache.commit_config_writes(writer, ConfigRepository(writer).values_by_categories)
    calls.clear()
    async with SessionLocal() as reader:
        service = ConfigService(reader)
        async def unexpected(*args, **kwargs):
            pytest.fail("warm registration should need no DB")
        service.repo.values_by_categories = unexpected
        registration = await service.get_registration_policy()
        assert registration.register_enabled is False
        assert registration.email_verify_enabled is False
        assert calls == [[SITE_CACHE_KEY, config_cache._CONFIG_CACHE_PREFIX + "auth_email"]]
