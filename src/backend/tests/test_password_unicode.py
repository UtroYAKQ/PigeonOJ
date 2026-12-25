"""Unicode 密码：新哈希 NFC，历史无标记 bcrypt 严格按原文字节验证。"""
from __future__ import annotations

import bcrypt
import httpx
import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.exceptions import APIError
from app.core.redis import redis_set_json
from app.models.user import User
from app.utils.security import hash_password, verify_password
from app.utils.validation import validate_password

from .conftest import api_login, register_user

NFD_PASSWORD = "中文密码五e\u0301"
NFC_PASSWORD = "中文密码五é"


@pytest.mark.no_db
def test_hash_canonical_equivalence_and_distinct_compatibility_chars() -> None:
    hashed = hash_password(NFD_PASSWORD)
    assert hashed.startswith("$nfc$$2")
    assert len(hashed) == 65 <= User.__table__.c.password.type.length
    assert verify_password(NFC_PASSWORD, hashed)
    assert verify_password(NFD_PASSWORD, hashed)
    assert not verify_password("中文密码五Ｅ", hashed)
    width_hash = hash_password("中文密码五Ａ")
    assert not verify_password("中文密码五A", width_hash)
    assert not verify_password("中文密码五Ａ ", width_hash)
    assert not verify_password("中文密碼五Ａ", width_hash)


@pytest.mark.no_db
def test_legacy_hash_keeps_exact_unicode_bytes() -> None:
    legacy_hash = bcrypt.hashpw(NFD_PASSWORD.encode(), bcrypt.gensalt()).decode()
    assert verify_password(NFD_PASSWORD, legacy_hash)
    assert not verify_password(NFC_PASSWORD, legacy_hash)
    assert not verify_password(NFD_PASSWORD, "$future$" + legacy_hash)
    assert not verify_password("中" * 25, legacy_hash)
    assert not verify_password("中文密码五\ud800", legacy_hash)


@pytest.mark.no_db
@pytest.mark.parametrize("password", ["中文密码测试", "中" * 24, "😀" * 18, "a" * 72, "e\u0301" * 36])
def test_new_password_valid_after_nfc(password: str) -> None:
    validate_password(password)
    assert verify_password(password, hash_password(password))


@pytest.mark.no_db
@pytest.mark.parametrize("password", ["中" * 5, "😀" * 5, "e\u0301" * 5, "中" * 25, "😀" * 19, "a" * 73, "a" * 5 + "\ud800"])
def test_new_password_invalid_after_nfc(password: str) -> None:
    with pytest.raises(APIError):
        validate_password(password)


async def test_registration_and_login_with_canonical_equivalent_passwords(client: httpx.AsyncClient) -> None:
    email = "unicode-new@pigeonoj.dev"
    await register_user(client, email, NFD_PASSWORD)
    assert await api_login(client, email, NFC_PASSWORD)
    assert await api_login(client, email, NFD_PASSWORD)
    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one()
        assert user.password.startswith("$nfc$$2")


async def test_legacy_login_then_change_and_reset_unicode_password(client: httpx.AsyncClient) -> None:
    email = "unicode-legacy@pigeonoj.dev"
    await register_user(client, email)
    legacy_hash = bcrypt.hashpw(NFD_PASSWORD.encode(), bcrypt.gensalt()).decode()
    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one()
        user.password = legacy_hash
        await db.commit()

    response = await client.post("/api/v1/auth/login", json={"email": email, "password": NFC_PASSWORD})
    assert response.json()["code"] == 2004
    token = await api_login(client, email, NFD_PASSWORD)
    headers = {"Authorization": f"Bearer {token}"}
    new_password = "新" + NFD_PASSWORD
    response = await client.post(
        "/api/v1/auth/change-password",
        headers=headers,
        json={"old_password": NFD_PASSWORD, "new_password": new_password},
    )
    assert response.json()["code"] == 0, response.text
    assert await api_login(client, email, "新" + NFC_PASSWORD)

    await redis_set_json(f"email:code:{email}:reset_password", {"code": "123456", "attempts": 0}, 600)
    response = await client.post(
        "/api/v1/auth/reset-password",
        json={"email": email, "code": "123456", "new_password": NFD_PASSWORD},
    )
    assert response.json()["code"] == 0, response.text
    assert await api_login(client, email, NFC_PASSWORD)
