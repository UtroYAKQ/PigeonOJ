"""Unified language config: schema, admin scope, exact limits and concurrency."""
import asyncio
import copy
import json
import uuid
from datetime import datetime

import pytest
from sqlalchemy import select, update

from app.core.database import SessionLocal
from app.core.exceptions import APIError, SYSTEM_INTERNAL_ERROR
from app.core.redis import get_redis
from app.core.config_cache import invalidate_config_cache
from app.models.judge import Submission
from app.models.system_config import SystemConfig
from app.models.user import User
from app.rpc import judge_jobs
from app.services.sandbox_config import load_sandbox_snapshot, parse_language_configs
from app.services.system_config import ConfigService

from .conftest import language_config_seed
from .test_judge_dispatch import _seed_problem_with_case

_CONFIG_URL = "/api/v1/admin/configs"
_RATIOS_URL = _CONFIG_URL + "/language-ratios"


async def _language_row(client, headers):
    data = (await client.get(_CONFIG_URL + "?category=sandbox", headers=headers)).json()["data"]
    rows = [row for row in data if row["config_key"] == "sandbox.languages"]
    assert len(rows) == 1
    return rows[0]


@pytest.mark.no_db
@pytest.mark.parametrize(("key", "invalid"), [
    ("time_ratio", True), ("time_ratio", 101), ("time_ratio", 0),
    ("time_ratio", float("inf")), ("time_ratio", "1"), ("memory_ratio", float("nan")),
    ("memory_min_mb", -1), ("network_enabled", "false"),
    ("output_limit_kb", True), ("cpu_cores", -1),
    ("created_at", "2026-01-01T00:00:00"),
])
def test_typed_language_config_rejects_invalid_values(key, invalid):
    value = language_config_seed()
    value["cpp17"][key] = invalid
    with pytest.raises(APIError) as exc:
        parse_language_configs(value)
    assert exc.value.code == SYSTEM_INTERNAL_ERROR


@pytest.mark.no_db
def test_typed_language_config_requires_exact_fields():
    value = language_config_seed()
    del value["cpp17"]["is_enabled"]
    with pytest.raises(APIError):
        parse_language_configs(value)
    value = language_config_seed()
    value["cpp17"]["unexpected"] = True
    with pytest.raises(APIError):
        parse_language_configs(value)
    with pytest.raises(APIError):
        parse_language_configs(None)


async def test_ratio_editor_updates_only_ratio_fields_and_metadata(client, admin_headers, user_headers):
    before = await _language_row(client, admin_headers)
    assert before["description"] == "语言执行环境配置"
    assert before["updated_by"] is None
    # Warm another session's category cache before writing.
    async with SessionLocal() as db:
        assert (await ConfigService(db).get_value("sandbox", "sandbox.languages", None))["cpp17"]["time_ratio"] == 1
    item = {"language": "cpp17", "time_ratio": 1.75, "memory_ratio": 2}
    response = await client.put(_RATIOS_URL, headers=admin_headers, json={"items": [item]})
    assert response.json()["code"] == 0 and item in response.json()["data"]
    after = await _language_row(client, admin_headers)
    assert after["id"] == before["id"] and after["updated_by"] == "管理员"
    assert datetime.fromisoformat(after["updated_at"]) > datetime.fromisoformat(before["updated_at"])
    expected = copy.deepcopy(before["config_value"])
    expected["cpp17"].update(time_ratio=1.75, memory_ratio=2, updated_at=after["config_value"]["cpp17"]["updated_at"])
    assert after["config_value"] == expected
    assert datetime.fromisoformat(expected["cpp17"]["updated_at"]) == datetime.fromisoformat(after["updated_at"])
    async with SessionLocal() as db:
        assert await ConfigService(db).get_value("sandbox", "sandbox.languages", None) == expected
    # A no-op save does not invent metadata or touch other configuration fields.
    response = await client.put(_RATIOS_URL, headers=admin_headers, json={"items": [item]})
    assert response.json()["code"] == 0
    assert await _language_row(client, admin_headers) == after
    assert (await client.put(_RATIOS_URL, headers=user_headers, json={"items": [item]})).status_code == 403


async def test_language_config_generic_write_and_invalid_ratios_are_rejected(client, admin_headers):
    before = await _language_row(client, admin_headers)
    value = copy.deepcopy(before["config_value"])
    value["cpp17"]["network_enabled"] = True
    resp = await client.put(_CONFIG_URL, headers=admin_headers, json={"items": [{"id": before["id"], "config_value": value}]})
    assert resp.status_code == 400
    good = {"language": "cpp17", "time_ratio": 2, "memory_ratio": 2}
    for items in ([good, good], [good, {**good, "language": "unknown"}],
                  [{**good, "time_ratio": True}], [{**good, "memory_ratio": 101}],
                  [{**good, "network_enabled": True}]):
        response = await client.put(_RATIOS_URL, headers=admin_headers, json={"items": items})
        assert response.status_code in (400, 422)
        assert await _language_row(client, admin_headers) == before


async def test_disjoint_concurrent_ratio_updates_preserve_both(client, admin_headers):
    async def update(lang, ratio):
        return await client.put(
            _RATIOS_URL, headers=admin_headers,
            json={"items": [{"language": lang, "time_ratio": ratio, "memory_ratio": ratio}]},
        )
    responses = await asyncio.gather(update("cpp17", 1.5), update("java21", 2.5))
    assert all(response.json()["code"] == 0 for response in responses)
    row = await _language_row(client, admin_headers)
    assert row["config_value"]["cpp17"]["time_ratio"] == 1.5
    assert row["config_value"]["java21"]["time_ratio"] == 2.5


@pytest.mark.parametrize(("change", "error"), [
    ("disable", "language is disabled"),
    ("remove", "invalid judge configuration"),
    ("malformed", "invalid judge configuration"),
])
async def test_dispatch_rejects_disabled_missing_or_invalid_committed_config(client, admin_headers, fake_storage, change, error):
    problem_id = uuid.UUID(await _seed_problem_with_case(fake_storage))
    # Direct DB operator change must be followed by invalidation before new jobs.
    async with SessionLocal() as db:
        snapshot = await ConfigService(db).get_value("sandbox", "sandbox.languages", None)
        assert snapshot["cpp17"]["is_enabled"]
        admin = (await db.scalars(select(User).where(User.email == "admin@pigeonoj.dev"))).one()
        submission = Submission(
            user_id=admin.id, problem_id=problem_id, language="cpp17", code="int main(){}", status="pending",
        )
        db.add(submission)
        row = (await db.scalars(select(SystemConfig).where(SystemConfig.config_key == "sandbox.languages"))).one()
        value = copy.deepcopy(row.config_value)
        if change == "disable":
            value["cpp17"]["is_enabled"] = False
        elif change == "remove":
            del value["cpp17"]
        else:
            value["cpp17"]["memory_ratio"] = True
        # PostgreSQL JSONB distinguishes true from 1.0 (Python dict equality does not).
        await db.execute(update(SystemConfig).where(SystemConfig.id == row.id).values(config_value=value))
        await db.commit()
        sid = submission.id
    await invalidate_config_cache("sandbox")
    async with SessionLocal() as db:
        assert await judge_jobs.build_job_bundle(db, sid) is None
        submission = await db.get(Submission, sid)
        assert submission.status == "system_error" and submission.error_message == error


@pytest.mark.parametrize("corruption", ["language_bool", "concurrency_text", "cooldown_overflow", "cooldown_bool"])
async def test_invalid_typed_redis_snapshot_is_repaired_from_committed_db(corruption):
    async with SessionLocal() as db:
        expected = await ConfigService(db).get_category_configs("sandbox")
    malformed = copy.deepcopy(expected)
    if corruption == "language_bool":
        malformed["sandbox.languages"]["cpp17"]["memory_ratio"] = True
    elif corruption == "concurrency_text":
        malformed["sandbox.judge_concurrency"] = "bad"
    elif corruption == "cooldown_overflow":
        malformed["sandbox.cooldown_seconds"] = 1e100
    else:
        malformed["sandbox.cooldown_seconds"] = True
    key = "system:config:v1:sandbox"
    await get_redis().set(key, json.dumps(malformed), ex=30)
    async with SessionLocal() as db:
        snapshot = await load_sandbox_snapshot(ConfigService(db))
    assert snapshot.languages["cpp17"].memory_ratio == 1
    repaired = await get_redis().get(key)
    assert json.loads(repaired) == expected


async def test_ratio_retry_repairs_cache_after_committed_write_failure(client, admin_headers, monkeypatch):
    from app.core import config_cache

    before = await _language_row(client, admin_headers)
    async with SessionLocal() as db:
        await load_sandbox_snapshot(ConfigService(db))
    item = {"language": "cpp17", "time_ratio": 2.75, "memory_ratio": 2}
    # Simulate unreachable Redis only at post-commit cache synchronization.
    # The cache implementation reports success only after real publication.
    old = config_cache.get_redis
    calls = 0

    class Unavailable:
        def __getattr__(self, name):
            async def fail(*args, **kwargs):
                from redis.exceptions import ConnectionError
                raise ConnectionError("test-only temporary outage")
            return fail

    def temporary_outage():
        nonlocal calls
        calls += 1
        return Unavailable()

    with monkeypatch.context() as patch:
        patch.setattr(config_cache, "get_redis", temporary_outage)
        response = await client.put(_RATIOS_URL, headers=admin_headers, json={"items": [item]})
    assert response.status_code == 503
    assert calls > 0
    assert config_cache.get_redis is old
    persisted = await _language_row(client, admin_headers)
    assert persisted["config_value"]["cpp17"]["time_ratio"] == 2.75
    assert persisted["updated_at"] != before["updated_at"]
    # Retry with the very same ratios; preserve metadata while repairing Redis.
    assert (await client.put(_RATIOS_URL, headers=admin_headers, json={"items": [item]})).json()["code"] == 0
    assert await _language_row(client, admin_headers) == persisted
    async with SessionLocal() as db:
        snapshot = await load_sandbox_snapshot(ConfigService(db))
    assert snapshot.languages["cpp17"].time_ratio == 2.75


async def test_generic_judge_control_update_validates_before_commit_and_publication(client, admin_headers):
    rows = (await client.get(_CONFIG_URL + "?category=sandbox", headers=admin_headers)).json()["data"]
    before = next(r for r in rows if r["config_key"] == "sandbox.judge_concurrency")
    key = "system:config:v1:sandbox"
    async with SessionLocal() as db:
        await load_sandbox_snapshot(ConfigService(db))
    cached_before = await get_redis().get(key)
    for invalid in (True, None, {}, "bad", 1.5, 1e100):
        response = await client.put(_CONFIG_URL, headers=admin_headers, json={"items": [{"id": before["id"], "config_value": invalid}]})
        assert response.status_code == 400
        rows = (await client.get(_CONFIG_URL + "?category=sandbox", headers=admin_headers)).json()["data"]
        assert next(r for r in rows if r["config_key"] == before["config_key"]) == before
        assert await get_redis().get(key) == cached_before
    # Preserve the documented integer conversion for existing string-valued configuration.
    response = await client.put(_CONFIG_URL, headers=admin_headers, json={"items": [{"id": before["id"], "config_value": "17"}]})
    assert response.status_code == 200
    async with SessionLocal() as db:
        assert (await load_sandbox_snapshot(ConfigService(db))).max_concurrent == 17
