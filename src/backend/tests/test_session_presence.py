"""个人设备和管理面板共用的在线契约。"""
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.core import dependency
from app.core.database import SessionLocal
from app.core.redis import SESSION_ACTIVE_KEY_PREFIX, get_redis
from app.models.user import User, UserSession
from app.repositories.session import SessionRepository
from app.utils.datetime import utcnow
from app.utils.security import hash_token


async def _active_at(token_hash):
    async with SessionLocal() as db:
        return await db.scalar(select(UserSession.last_active_at).where(UserSession.token == token_hash))


@pytest.mark.parametrize("action", ["ban", "freeze"])
async def test_blocked_account_is_not_online(client, user_headers, admin_headers, action):
    token_hash = hash_token(user_headers["Authorization"].split()[1])
    async with SessionLocal() as db:
        uid = await db.scalar(select(UserSession.user_id).where(UserSession.token == token_hash))
    before = await _active_at(token_hash)
    assert await get_redis().get(SESSION_ACTIVE_KEY_PREFIX + token_hash) is None
    block = await client.post(f"/api/v1/admin/users/{uid}/{action}", headers=admin_headers, json={})
    assert block.json()["code"] == 0
    denied = await client.get("/api/v1/users/me", headers=user_headers)
    assert denied.status_code == 403
    assert await _active_at(token_hash) == before
    listing = await client.get("/api/v1/admin/users/online", headers=admin_headers, params={"keyword": "user@"})
    assert listing.json()["data"]["total"] == 0


async def test_online_windows_and_expired_freeze(client, admin_headers, user_headers, monkeypatch):
    now = utcnow()
    token_hash = hash_token(user_headers["Authorization"].split()[1])
    async with SessionLocal() as db:
        uid = await db.scalar(select(UserSession.user_id).where(UserSession.token == token_hash))
        user = await db.get(User, uid)
        user.status, user.frozen_until = "frozen", now - timedelta(seconds=1)
        for label, age, revoked, expired in [
            ("edge", 300, False, False), ("stale", 301, False, False),
            ("expired", 3, False, True), ("revoked", 3, True, False),
        ]:
            db.add(UserSession(user_id=uid, token=hash_token(label), device_info=label,
                               last_active_at=now - timedelta(seconds=age),
                               expires_at=now + timedelta(days=-1 if expired else 1),
                               revoked_at=now if revoked else None))
        await db.commit()
    monkeypatch.setattr("app.services.user.profile.utcnow", lambda: now)
    monkeypatch.setattr("app.repositories.session.utcnow", lambda: now)
    devices = (await client.get("/api/v1/users/me/sessions", headers=user_headers)).json()["data"]
    assert {s["device_info"] for s in devices if not s["current"]} == {"edge", "stale"}
    assert {s["device_info"] for s in devices if not s["current"] and s["online"]} == {"edge"}
    assert [s["online"] for s in devices if s["current"]] == [True]
    online = (await client.get("/api/v1/admin/users/online", headers=admin_headers,
                               params={"keyword": "user@"})).json()["data"]
    assert online["total"] == 2
    assert {s["device_info"] for s in online["items"]} == {s["device_info"] for s in devices if s["online"]}


@pytest.mark.parametrize("newer_claim", [False, True])
async def test_failed_activity_commit_does_not_block_retry(user_headers, client, monkeypatch, newer_claim):
    token_hash = hash_token(user_headers["Authorization"].split()[1])
    key = SESSION_ACTIVE_KEY_PREFIX + token_hash
    redis = get_redis()
    before = await _active_at(token_hash)
    original = dependency.SessionLocal

    def failing_session():
        db = original()

        async def fail():
            if newer_claim:
                # 模拟本次请求写入变慢、租约过期后另一请求已占用该标记。
                await redis.set(key, "new-worker", ex=30)
            raise RuntimeError("simulated activity commit failure")

        db.commit = fail
        return db

    monkeypatch.setattr(dependency, "SessionLocal", failing_session)
    assert (await client.get("/api/v1/users/me", headers=user_headers)).json()["code"] == 0
    assert await _active_at(token_hash) == before
    if newer_claim:
        assert await redis.get(key) == "new-worker"
    else:
        assert await redis.get(key) is None
        monkeypatch.setattr(dependency, "SessionLocal", original)
        assert (await client.get("/api/v1/users/me", headers=user_headers)).json()["code"] == 0
        assert await _active_at(token_hash) > before


async def test_activity_claim_serializes_writes_and_timestamp_is_monotone(user_headers, monkeypatch):
    token_hash = hash_token(user_headers["Authorization"].split()[1])
    original = SessionRepository.touch_activity
    calls = 0

    async def count_write(self, token, now):
        nonlocal calls
        calls += 1
        await original(self, token, now)

    monkeypatch.setattr(SessionRepository, "touch_activity", count_write)
    await asyncio.gather(*(dependency._touch_session_activity(token_hash) for _ in range(8)))
    assert calls == 1
    assert 0 < await get_redis().ttl(SESSION_ACTIVE_KEY_PREFIX + token_hash) <= 30
    latest = await _active_at(token_hash)
    async with SessionLocal() as db:
        await original(SessionRepository(db), token_hash, latest - timedelta(seconds=30))
        await db.commit()
    assert await _active_at(token_hash) == latest


async def test_activity_falls_back_to_db_if_redis_is_down(user_headers, monkeypatch):
    token_hash = hash_token(user_headers["Authorization"].split()[1])
    before = await _active_at(token_hash)
    offline = AsyncMock()
    offline.set.side_effect = ConnectionError("simulated redis outage")
    monkeypatch.setattr(dependency, "get_redis", lambda: offline)
    await dependency._touch_session_activity(token_hash)
    assert await _active_at(token_hash) > before
