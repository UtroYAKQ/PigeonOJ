"""对外个人主页（docs/contracts.md §4.5 / §4.6）。

口径：匿名可访问；只暴露公开社交字段、关注计数、做题活跃聚合与公开题解 / 广场内容；
封禁 / 注销目标 404；非全站公开题目的题解不出现在聚合里。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.database import SessionLocal
from app.enums import UserStatus
from app.models.problem import Problem
from app.models.user import User

from .conftest import api_login, register_user
from .test_community import _flush_redis

PASSWORD = "Pass@123"


async def _user_id(email: str) -> uuid.UUID:
    async with SessionLocal() as db:
        return (await db.execute(select(User).where(User.email == email))).scalar_one().id


async def _set_status(user_id: uuid.UUID, status: UserStatus) -> None:
    async with SessionLocal() as db:
        user = await db.get(User, user_id)
        assert user is not None
        user.status = status
        await db.commit()


async def _login(client, email: str) -> dict[str, str]:
    token = await api_login(client, email, PASSWORD)
    return {"Authorization": f"Bearer {token}"}


async def _create_problem(
    client, admin_headers, *, publish: bool = True, **overrides
) -> str:
    payload = {
        "title": "公开题",
        "background": "经典入门题",
        "description": "题面",
        "input_description": "输入",
        "output_description": "输出",
    }
    payload.update(overrides)
    resp = await client.post("/api/v1/problems", json=payload, headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    pid = resp.json()["data"]["id"]
    if publish:
        async with SessionLocal() as db:
            row = await db.get(Problem, uuid.UUID(pid))
            row.status = "published"
            row.verified_at = datetime.now(timezone.utc)
            row.published_at = datetime.now(timezone.utc)
            await db.commit()
    return pid


async def _hide_problem(pid: str) -> None:
    """模拟题目转为非全站公开：公开主页聚合里其题解必须消失。"""
    async with SessionLocal() as db:
        row = await db.get(Problem, uuid.UUID(pid))
        row.visibility = "private"
        await db.commit()


async def test_public_profile_exposes_only_public_fields(client, admin_headers) -> None:
    await register_user(client, "alice@pigeonoj.dev", nickname="Alice")
    await register_user(client, "bob@pigeonoj.dev", nickname="Bob")
    alice_id = await _user_id("alice@pigeonoj.dev")
    alice_headers = await _login(client, "alice@pigeonoj.dev")
    bob_headers = await _login(client, "bob@pigeonoj.dev")

    await client.put(
        "/api/v1/users/me", json={"signature": "热爱算法"}, headers=alice_headers
    )
    await client.post(f"/api/v1/users/{alice_id}/follow", headers=bob_headers)

    resp = await client.get(f"/api/v1/users/{alice_id}")
    body = resp.json()
    assert body["code"] == 0, body
    data = body["data"]
    assert data["nickname"] == "Alice"
    assert data["signature"] == "热爱算法"
    assert data["followers_count"] == 1
    assert data["following_count"] == 0
    assert data["is_following"] is False
    assert data["is_followed_by"] is False
    assert data["is_self"] is False
    for hidden in ("email", "status", "theme", "editor_font_size", "last_login_at"):
        assert hidden not in data

    # 登录 viewer 可见自己的关注关系；本人访问 is_self
    resp = await client.get(f"/api/v1/users/{alice_id}", headers=bob_headers)
    assert resp.json()["data"]["is_following"] is True
    resp = await client.get(f"/api/v1/users/{alice_id}", headers=alice_headers)
    assert resp.json()["data"]["is_self"] is True


async def test_public_profile_hidden_for_banned_user(client) -> None:
    await register_user(client, "carol@pigeonoj.dev", nickname="Carol")
    carol_id = await _user_id("carol@pigeonoj.dev")
    await _set_status(carol_id, UserStatus.BANNED)

    resp = await client.get(f"/api/v1/users/{carol_id}")
    assert resp.status_code == 404
    assert resp.json()["code"] == 3001


async def test_public_activity_solutions_and_plaza(client, admin_headers) -> None:
    await register_user(client, "dave@pigeonoj.dev", nickname="Dave")
    dave_id = await _user_id("dave@pigeonoj.dev")
    dave_headers = await _login(client, "dave@pigeonoj.dev")

    public_pid = await _create_problem(client, admin_headers, title="公开题")
    hidden_pid = await _create_problem(client, admin_headers, title="将转为私有")

    for pid, title in ((public_pid, "公开题解"), (hidden_pid, "私有化题解")):
        resp = await client.post(
            f"/api/v1/problems/{pid}/solutions",
            json={"title": title, "content": "正文"},
            headers=dave_headers,
        )
        assert resp.json()["code"] == 0, resp.text
        await _flush_redis()

    await _hide_problem(hidden_pid)

    # 公开题解只出「题目全站公开且已发布」的那篇
    resp = await client.get(f"/api/v1/users/{dave_id}/solutions")
    body = resp.json()
    assert body["code"] == 0, body
    data = body["data"]
    assert data["total"] == 1
    assert data["items"][0]["title"] == "公开题解"
    assert data["items"][0]["problem_id"] == public_pid
    assert data["items"][0]["author"]["nickname"] == "Dave"

    # 题海星图：匿名可读，返回每日聚合与精简汇总（不含错题本 / 参赛等私有统计）
    resp = await client.get(f"/api/v1/users/{dave_id}/activity")
    body = resp.json()
    assert body["code"] == 0, body
    assert "activity" in body["data"]
    assert "summary" in body["data"]
    assert "bookmark_count" not in body["data"]["summary"]

    # 广场内容：发布后可见，下架后消失
    resp = await client.post(
        "/api/v1/plaza",
        json={"title": "我的分享", "description": "分享正文"},
        headers=dave_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    post_id = resp.json()["data"]["id"]
    resp = await client.get(f"/api/v1/users/{dave_id}/plaza-posts")
    data = resp.json()["data"]
    assert data["total"] == 1
    assert data["items"][0]["title"] == "我的分享"

    await client.delete(f"/api/v1/plaza/{post_id}", headers=dave_headers)
    resp = await client.get(f"/api/v1/users/{dave_id}/plaza-posts")
    assert resp.json()["data"]["total"] == 0