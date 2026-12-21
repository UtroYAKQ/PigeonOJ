"""认证模块集成测试（docs/contracts.md §4）：验证码 / 注册 / 登录 / 登出 / 改密 / 换绑。

每个会变更账号状态的用例使用独立注册的账号，避免互相污染。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.redis import redis_set_json
from app.enums import UserStatus
from app.models.user import User
from app.repositories.user import UserRepository

from .conftest import api_login, register_user

PASSWORD = "Pass@123"


async def test_health(client: httpx.AsyncClient) -> None:
    resp = await client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["status"] == "ok"


async def test_email_code_and_register(client: httpx.AsyncClient) -> None:
    email = "new@pigeonoj.dev"
    resp = await client.post("/api/v1/auth/email-code", json={"email": email, "purpose": "register"})
    assert resp.json()["code"] == 0
    await register_user(client, email)
    # 重复注册 → 3002
    await redis_set_json(f"email:code:{email}:register", {"code": "123456", "attempts": 0}, 600)
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "code": "123456", "password": PASSWORD, "nickname": "重复"},
    )
    assert resp.json()["code"] == 3002


async def test_register_wrong_code(client: httpx.AsyncClient) -> None:
    await redis_set_json("email:code:bad@pigeonoj.dev:register", {"code": "123456", "attempts": 0}, 600)
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": "bad@pigeonoj.dev", "code": "000000", "password": PASSWORD, "nickname": "错误验证码"},
    )
    assert resp.json()["code"] == 2004


async def test_login_success_and_wrong_password(client: httpx.AsyncClient) -> None:
    resp = await client.post("/api/v1/auth/login", json={"email": "user@pigeonoj.dev", "password": "User@123"})
    assert resp.json()["code"] == 0
    data = resp.json()["data"]
    assert data["token"]
    assert data["user"]["email"] == "user@pigeonoj.dev"
    assert "password" not in data["user"]

    # 邮箱大小写不敏感：大小写变体同样登录到同一账号
    resp = await client.post("/api/v1/auth/login", json={"email": "USER@PigeonOJ.dev", "password": "User@123"})
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["user"]["email"] == "user@pigeonoj.dev"

    resp = await client.post("/api/v1/auth/login", json={"email": "user@pigeonoj.dev", "password": "wrong"})
    assert resp.json()["code"] == 2004


async def test_register_rejects_invalid_email(client: httpx.AsyncClient) -> None:
    """非法邮箱格式 / 超长地址在注册入口即拒绝（1001），不进入验证码与落库链路。"""
    for email in ["plainaddress", "a@b.c", "a@-bad.com", "a@b..com", f"{'a' * 250}@b.com"]:
        resp = await client.post(
            "/api/v1/auth/register",
            json={"email": email, "code": "123456", "password": PASSWORD, "nickname": "非法邮箱"},
        )
        assert resp.json()["code"] == 1001, email

    resp = await client.post("/api/v1/auth/email-code", json={"email": "a@b", "purpose": "register"})
    assert resp.json()["code"] == 1001


async def test_register_normalizes_email_case(client: httpx.AsyncClient) -> None:
    """注册邮箱统一小写落库；大小写变体视为同一邮箱（不能重复注册）。"""
    await register_user(client, "Mixed.Case@pigeonoj.dev")
    async with SessionLocal() as db:
        row = (await db.execute(select(User).where(User.email == "mixed.case@pigeonoj.dev"))).scalar_one()
        assert row.email == "mixed.case@pigeonoj.dev"

    await redis_set_json("email:code:mixed.case@pigeonoj.dev:register", {"code": "123456", "attempts": 0}, 600)
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": "MIXED.CASE@pigeonoj.dev", "code": "123456", "password": PASSWORD, "nickname": "重复"},
    )
    assert resp.json()["code"] == 3002


async def test_login_failures_trigger_temporary_freeze(client: httpx.AsyncClient) -> None:
    """连续 5 次密码错误 → 短时冻结落库（frozen + frozen_until）：期内正确密码也拒绝，到期自动恢复。"""
    email = "lock-victim@pigeonoj.dev"
    await register_user(client, email)
    for _ in range(4):
        resp = await client.post("/api/v1/auth/login", json={"email": email, "password": "bad-pass"})
        assert resp.json()["code"] == 2004

    # 第 5 次失败触发临时冻结（429 / 4002）
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": "bad-pass"})
    assert resp.json()["code"] == 4002

    # 冻结期登录（正确密码）同样被拒；账号状态 = frozen 且带到期时间
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert resp.json()["code"] == 3002
    async with SessionLocal() as db:
        row = (await db.execute(select(User).where(User.email == email))).scalar_one()
        assert row.status == "frozen"
        assert row.frozen_until is not None

    # 冻结到期（frozen_until 置为过去）→ 登录自动恢复 active 并成功
    async with SessionLocal() as db:
        row = (await db.execute(select(User).where(User.email == email))).scalar_one()
        row.frozen_until = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()
    resp = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert resp.json()["code"] == 0
    async with SessionLocal() as db:
        row = (await db.execute(select(User).where(User.email == email))).scalar_one()
        assert row.status == "active"
        assert row.frozen_until is None


@pytest.mark.parametrize("status", [UserStatus.BANNED, UserStatus.DELETED])
async def test_login_freeze_transitions_respect_terminal_status(client: httpx.AsyncClient, status: UserStatus) -> None:
    email = f"terminal-{status}@pigeonoj.dev"
    await register_user(client, email)
    now = datetime.now(timezone.utc)
    async with SessionLocal() as pending, SessionLocal() as moderation:
        stale = await UserRepository(pending).get_by_email(email)
        assert stale is not None and stale.status == UserStatus.ACTIVE
        moderated = await moderation.get(User, stale.id)
        moderated.status = status
        await moderation.commit()

        repo = UserRepository(pending)
        assert not await repo.freeze_after_login_failures(stale.id, now + timedelta(minutes=15))
        assert not await repo.thaw_expired_login_freeze(stale.id, now)
        await pending.commit()

    async with SessionLocal() as db:
        row = await UserRepository(db).get_by_email(email)
        assert row is not None and row.status == status
        assert row.frozen_until is None


@pytest.mark.parametrize("freeze_minutes", [None, 15])
async def test_expired_freeze_transition_respects_replacement(
    client: httpx.AsyncClient, freeze_minutes: int | None,
) -> None:
    email = f"replaced-freeze-{freeze_minutes or 'manual'}@pigeonoj.dev"
    await register_user(client, email)
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        row = await UserRepository(db).get_by_email(email)
        row.status = UserStatus.FROZEN
        row.frozen_until = now - timedelta(minutes=1)
        await db.commit()

    async with SessionLocal() as pending, SessionLocal() as moderation:
        stale = await UserRepository(pending).get_by_email(email)
        assert stale is not None and stale.frozen_until < now
        replacement = now + timedelta(minutes=freeze_minutes) if freeze_minutes is not None else None
        moderated = await moderation.get(User, stale.id)
        moderated.frozen_until = replacement
        await moderation.commit()

        assert not await UserRepository(pending).thaw_expired_login_freeze(stale.id, now)
        await pending.refresh(stale)
        assert stale.status == UserStatus.FROZEN
        assert stale.frozen_until == replacement


async def test_logout_revokes_session(client: httpx.AsyncClient) -> None:
    await register_user(client, "logout@pigeonoj.dev")
    token = await api_login(client, "logout@pigeonoj.dev", PASSWORD)
    resp = await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert resp.json()["code"] == 0
    resp = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.json()["code"] == 2002


async def test_change_password(client: httpx.AsyncClient) -> None:
    await register_user(client, "pwd@pigeonoj.dev")
    token = await api_login(client, "pwd@pigeonoj.dev", PASSWORD)
    headers = {"Authorization": f"Bearer {token}"}
    resp = await client.post(
        "/api/v1/auth/change-password", json={"old_password": "wrong-old", "new_password": "NewPass@123"}, headers=headers
    )
    assert resp.json()["code"] == 2004
    resp = await client.post(
        "/api/v1/auth/change-password", json={"old_password": PASSWORD, "new_password": "NewPass@123"}, headers=headers
    )
    assert resp.json()["code"] == 0
    resp = await client.post("/api/v1/auth/login", json={"email": "pwd@pigeonoj.dev", "password": "NewPass@123"})
    assert resp.json()["code"] == 0


async def test_change_email(client: httpx.AsyncClient) -> None:
    await register_user(client, "mail@pigeonoj.dev")
    token = await api_login(client, "mail@pigeonoj.dev", PASSWORD)
    await redis_set_json("email:code:mail-new@pigeonoj.dev:change_email", {"code": "123456", "attempts": 0}, 600)
    resp = await client.post(
        "/api/v1/auth/change-email",
        json={"new_email": "mail-new@pigeonoj.dev", "code": "123456"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.json()["code"] == 0
    resp = await client.post("/api/v1/auth/login", json={"email": "mail-new@pigeonoj.dev", "password": PASSWORD})
    assert resp.json()["code"] == 0


async def test_reset_password(client: httpx.AsyncClient) -> None:
    await register_user(client, "reset@pigeonoj.dev")
    await redis_set_json("email:code:reset@pigeonoj.dev:reset_password", {"code": "123456", "attempts": 0}, 600)
    resp = await client.post(
        "/api/v1/auth/reset-password",
        json={"email": "reset@pigeonoj.dev", "code": "123456", "new_password": "Reset@123"},
    )
    assert resp.json()["code"] == 0
    resp = await client.post("/api/v1/auth/login", json={"email": "reset@pigeonoj.dev", "password": "Reset@123"})
    assert resp.json()["code"] == 0
