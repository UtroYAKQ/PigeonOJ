"""用户社交关注：关注 / 取关 / 关注列表 / 粉丝列表 / 用户搜索（docs/contracts.md §4.2）。"""
from __future__ import annotations

import uuid

import httpx
from sqlalchemy import select

from app.core.database import SessionLocal
from app.enums import UserStatus
from app.models.user import User, UserFollow

from .conftest import api_login, register_user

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


async def _login(client: httpx.AsyncClient, email: str) -> dict[str, str]:
    token = await api_login(client, email, PASSWORD)
    return {"Authorization": f"Bearer {token}"}


async def test_follow_unfollow_and_lists(client: httpx.AsyncClient) -> None:
    await register_user(client, "alice@pigeonoj.dev", nickname="Alice")
    await register_user(client, "bob@pigeonoj.dev", nickname="Bob")
    alice_id = await _user_id("alice@pigeonoj.dev")
    bob_id = await _user_id("bob@pigeonoj.dev")
    alice_headers = await _login(client, "alice@pigeonoj.dev")
    bob_headers = await _login(client, "bob@pigeonoj.dev")

    # Bob 关注 Alice：Alice 粉丝 +1，Bob 关注 +1
    resp = await client.post(f"/api/v1/users/{alice_id}/follow", headers=bob_headers)
    body = resp.json()
    assert body["code"] == 0, body
    assert body["data"] == {
        "is_following": True,
        "is_followed_by": False,
        "followers_count": 1,
        "following_count": 0,
    }

    # 重复关注幂等，不重复计数
    resp = await client.post(f"/api/v1/users/{alice_id}/follow", headers=bob_headers)
    assert resp.json()["data"]["followers_count"] == 1

    # 匿名可看粉丝列表；不返回邮箱 / 状态等私有字段
    resp = await client.get(f"/api/v1/users/{alice_id}/followers")
    data = resp.json()["data"]
    assert data["total"] == 1 and len(data["items"]) == 1
    follower = data["items"][0]
    assert follower["id"] == str(bob_id)
    assert follower["nickname"] == "Bob"
    assert follower["is_following"] is False
    assert follower["is_followed_by"] is False
    assert "email" not in follower
    assert "status" not in follower
    assert follower["followed_at"]

    # Alice 登录看自己的粉丝：Bob 已关注她 → is_followed_by=true
    resp = await client.get(
        f"/api/v1/users/{alice_id}/followers", headers=alice_headers
    )
    assert resp.json()["data"]["items"][0]["is_followed_by"] is True

    # Bob 的「我的关注」包含 Alice
    resp = await client.get(f"/api/v1/users/{bob_id}/following", headers=bob_headers)
    following = resp.json()["data"]
    assert following["total"] == 1
    assert following["items"][0]["id"] == str(alice_id)
    assert following["items"][0]["is_following"] is True

    # 互相关注：Alice 回关 Bob
    resp = await client.post(f"/api/v1/users/{bob_id}/follow", headers=alice_headers)
    assert resp.json()["data"]["is_following"] is True
    assert resp.json()["data"]["followers_count"] == 1
    resp = await client.get(f"/api/v1/users/{bob_id}/followers", headers=bob_headers)
    mutual = resp.json()["data"]["items"][0]
    assert mutual["is_following"] is True and mutual["is_followed_by"] is True

    # 取关幂等
    resp = await client.delete(f"/api/v1/users/{alice_id}/follow", headers=bob_headers)
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["is_following"] is False
    assert resp.json()["data"]["followers_count"] == 0
    resp = await client.delete(f"/api/v1/users/{alice_id}/follow", headers=bob_headers)
    assert resp.json()["code"] == 0


async def test_follow_rejects_self_missing_and_invisible(client: httpx.AsyncClient) -> None:
    await register_user(client, "self@pigeonoj.dev", nickname="Self")
    await register_user(client, "gone@pigeonoj.dev", nickname="Gone")
    user_id = await _user_id("self@pigeonoj.dev")
    gone_id = await _user_id("gone@pigeonoj.dev")
    headers = await _login(client, "self@pigeonoj.dev")
    gone_headers = await _login(client, "gone@pigeonoj.dev")

    # 未登录 → 2001
    resp = await client.post(f"/api/v1/users/{user_id}/follow")
    assert resp.json()["code"] == 2001

    # 自关注 → 1001
    resp = await client.post(f"/api/v1/users/{user_id}/follow", headers=headers)
    assert resp.status_code == 400
    assert resp.json()["code"] == 1001

    # 不存在 → 3001
    resp = await client.post(f"/api/v1/users/{uuid.uuid4()}/follow", headers=headers)
    assert resp.status_code == 404
    assert resp.json()["code"] == 3001

    # 已存在的关系在目标封禁后仍可正常取消（死关系可清理）
    resp = await client.post(f"/api/v1/users/{gone_id}/follow", headers=headers)
    assert resp.json()["code"] == 0
    await _set_status(gone_id, UserStatus.BANNED)
    resp = await client.delete(f"/api/v1/users/{gone_id}/follow", headers=headers)
    assert resp.json()["code"] == 0

    # banned / deleted 目标按不存在处理（不泄漏账号状态）
    resp = await client.post(f"/api/v1/users/{gone_id}/follow", headers=headers)
    assert resp.json()["code"] == 3001
    resp = await client.get(f"/api/v1/users/{gone_id}/following")
    assert resp.json()["code"] == 3001

    await _set_status(gone_id, UserStatus.DELETED)
    resp = await client.post(f"/api/v1/users/{gone_id}/follow", headers=headers)
    assert resp.json()["code"] == 3001


async def test_follow_lists_hide_invisible_accounts(client: httpx.AsyncClient) -> None:
    await register_user(client, "viewer@pigeonoj.dev", nickname="Viewer")
    await register_user(client, "visible@pigeonoj.dev", nickname="Visible")
    await register_user(client, "hidden@pigeonoj.dev", nickname="Hidden")
    viewer_id = await _user_id("viewer@pigeonoj.dev")
    visible_id = await _user_id("visible@pigeonoj.dev")
    hidden_id = await _user_id("hidden@pigeonoj.dev")
    viewer_headers = await _login(client, "viewer@pigeonoj.dev")

    await client.post(f"/api/v1/users/{visible_id}/follow", headers=viewer_headers)
    await client.post(f"/api/v1/users/{hidden_id}/follow", headers=viewer_headers)

    resp = await client.get(f"/api/v1/users/{viewer_id}/following", headers=viewer_headers)
    assert resp.json()["data"]["total"] == 2

    # 封禁后：列表与计数都过滤，但关系行保留（解封恢复）
    await _set_status(hidden_id, UserStatus.BANNED)
    resp = await client.get(f"/api/v1/users/{viewer_id}/following", headers=viewer_headers)
    data = resp.json()["data"]
    assert data["total"] == 1
    assert [item["id"] for item in data["items"]] == [str(visible_id)]

    async with SessionLocal() as db:
        edge = (
            await db.execute(
                select(UserFollow).where(
                    UserFollow.follower_id == viewer_id,
                    UserFollow.followee_id == hidden_id,
                )
            )
        ).scalar_one_or_none()
        assert edge is not None

    await _set_status(hidden_id, UserStatus.ACTIVE)
    resp = await client.get(f"/api/v1/users/{viewer_id}/following", headers=viewer_headers)
    assert resp.json()["data"]["total"] == 2


async def test_follow_limit(client: httpx.AsyncClient, monkeypatch) -> None:
    from app.services.user import social as social_service

    monkeypatch.setattr(social_service, "MAX_FOLLOWING", 1)
    await register_user(client, "limit@pigeonoj.dev", nickname="Limit")
    await register_user(client, "one@pigeonoj.dev", nickname="One")
    await register_user(client, "two@pigeonoj.dev", nickname="Two")
    one_id = await _user_id("one@pigeonoj.dev")
    two_id = await _user_id("two@pigeonoj.dev")
    headers = await _login(client, "limit@pigeonoj.dev")

    resp = await client.post(f"/api/v1/users/{one_id}/follow", headers=headers)
    assert resp.json()["code"] == 0
    resp = await client.post(f"/api/v1/users/{two_id}/follow", headers=headers)
    assert resp.status_code == 409
    assert resp.json()["code"] == 3002


async def test_follow_list_pagination_and_keyword(client: httpx.AsyncClient) -> None:
    await register_user(client, "fan@pigeonoj.dev", nickname="Fan")
    names = ["Alpha", "Beta", "Gamma"]
    ids: dict[str, uuid.UUID] = {}
    for index, name in enumerate(names):
        email = f"target{index}@pigeonoj.dev"
        await register_user(client, email, nickname=name)
        ids[name] = await _user_id(email)
    fan_id = await _user_id("fan@pigeonoj.dev")
    headers = await _login(client, "fan@pigeonoj.dev")
    for name in names:
        resp = await client.post(f"/api/v1/users/{ids[name]}/follow", headers=headers)
        assert resp.json()["code"] == 0

    resp = await client.get(
        f"/api/v1/users/{fan_id}/following?page=1&page_size=2", headers=headers
    )
    data = resp.json()["data"]
    assert data["total"] == 3 and len(data["items"]) == 2 and data["page"] == 1

    resp = await client.get(
        f"/api/v1/users/{fan_id}/following?page=2&page_size=2", headers=headers
    )
    assert len(resp.json()["data"]["items"]) == 1

    resp = await client.get(
        f"/api/v1/users/{fan_id}/following?keyword=bet", headers=headers
    )
    data = resp.json()["data"]
    assert data["total"] == 1 and data["items"][0]["nickname"] == "Beta"


async def test_user_search(client: httpx.AsyncClient) -> None:
    await register_user(client, "searcher@pigeonoj.dev", nickname="Searcher")
    await register_user(client, "alice@pigeonoj.dev", nickname="Alice")
    await register_user(client, "alicefan@pigeonoj.dev", nickname="AliceFan")
    alicefan_id = await _user_id("alicefan@pigeonoj.dev")
    headers = await _login(client, "searcher@pigeonoj.dev")

    resp = await client.get("/api/v1/users/search?keyword=alice", headers=headers)
    data = resp.json()["data"]
    assert [item["nickname"] for item in data] == ["Alice", "AliceFan"]
    assert all("email" not in item for item in data)

    # 关注后搜索结果带 is_following
    await client.post(f"/api/v1/users/{alicefan_id}/follow", headers=headers)
    resp = await client.get("/api/v1/users/search?keyword=alicefan", headers=headers)
    item = resp.json()["data"][0]
    assert item["is_following"] is True

    # 搜索需登录 / 关键字不能为空
    resp = await client.get("/api/v1/users/search?keyword=alice")
    assert resp.json()["code"] == 2001
    resp = await client.get("/api/v1/users/search?keyword=", headers=headers)
    assert resp.status_code == 400
    assert resp.json()["code"] == 1001
