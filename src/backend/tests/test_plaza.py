"""广场集成测试：内容生命周期、管理端点、功能开关与评论
（docs/contracts.md §11.5；广场内容为标题 + Markdown 说明，评论挂 plaza_post 目标）。"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.system_config import SystemConfig
from .test_community import _flush_redis, _user_headers


async def _create_share(client, headers, **overrides) -> dict:
    payload = {
        "title": "社区分享模板",
        "description": "一段可复用的社区分享说明。",
    }
    payload.update(overrides)
    resp = await client.post("/api/v1/plaza", json=payload, headers=headers)
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]


async def _set_switch(**switches) -> None:
    async with SessionLocal() as db:
        row = (
            await db.execute(
                select(SystemConfig).where(
                    SystemConfig.category == "community",
                    SystemConfig.config_key == "community.feature_switches",
                )
            )
        ).scalar_one()
        row.config_value = {"solutions": True, "comments": True, **switches}
        await db.commit()
    from app.core.config_cache import invalidate_config_cache

    await invalidate_config_cache("community")


@pytest.mark.asyncio
async def test_plaza_lifecycle(client, admin_headers, user_headers):
    share = await _create_share(client, user_headers)
    sid = share["id"]
    assert share["status"] == "published"
    assert share["author"]["nickname"] == "普通用户"
    assert "description" in share

    # 频控 60s：第二个分享 4002，清 Redis 后继续
    resp = await client.post(
        "/api/v1/plaza",
        json={"title": "x", "description": "y"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 4002
    await _flush_redis()

    # 列表 published 可见；详情含完整说明
    resp = await client.get("/api/v1/plaza")
    assert resp.json()["data"]["total"] == 1
    resp = await client.get(f"/api/v1/plaza/{sid}")
    assert resp.json()["data"]["description"] == "一段可复用的社区分享说明。"

    # owner 删除（软下架）→ 匿名 404，作者可读；admin 恢复
    assert (await client.delete(f"/api/v1/plaza/{sid}", headers=user_headers)).json()["code"] == 0
    assert (await client.get(f"/api/v1/plaza/{sid}")).json()["code"] == 3001
    assert (await client.get(f"/api/v1/plaza/{sid}", headers=user_headers)).json()["data"]["status"] == "removed"
    assert (
        await client.put(
            f"/api/v1/admin/plaza/{sid}/status",
            json={"status": "published"},
            headers=admin_headers,
        )
    ).json()["code"] == 0
    assert (await client.get(f"/api/v1/plaza/{sid}")).json()["code"] == 0

    # 他人删除 2003
    other = await _user_headers(client, "coder2@pigeonoj.dev")
    await _flush_redis()
    resp = await client.post(
        "/api/v1/plaza",
        json={"title": "别人的分享", "description": "说明"},
        headers=other,
    )
    other_sid = resp.json()["data"]["id"]
    assert (await client.delete(f"/api/v1/plaza/{other_sid}", headers=user_headers)).json()["code"] == 2003

    # 管理列表 / 详情（全状态；含完整说明）
    resp = await client.get("/api/v1/admin/plaza", headers=admin_headers)
    assert resp.json()["data"]["total"] == 2
    resp = await client.get(f"/api/v1/admin/plaza/{sid}", headers=admin_headers)
    assert resp.json()["data"]["description"] == "一段可复用的社区分享说明。"
    assert (await client.get("/api/v1/admin/plaza", headers=user_headers)).json()["code"] == 2003

    # 广场内容支持评论：published 目标可发表、可读取
    resp = await client.post(
        "/api/v1/comments",
        json={"target_type": "plaza_post", "target_id": sid, "content": "收藏了"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(f"/api/v1/comments?target_type=plaza_post&target_id={sid}")
    assert resp.json()["data"]["total"] == 1

    # 举报目标存在性：plaza_post 可举报、重复 3003
    resp = await client.post(
        "/api/v1/reports",
        json={"target_type": "plaza_post", "target_id": sid, "reason": "抄袭"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0
    resp = await client.post(
        "/api/v1/reports",
        json={"target_type": "plaza_post", "target_id": sid, "reason": "再报"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 3003


@pytest.mark.asyncio
async def test_plaza_feature_switch(client, admin_headers, user_headers):
    """codes 开关关闭：创建 / 编辑 / 删除 3002，浏览不受影响。"""
    share = await _create_share(client, admin_headers)
    await _set_switch(plaza=False)

    resp = await client.post(
        "/api/v1/plaza",
        json={"title": "开关关闭", "description": "内容"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 3002
    assert (await client.get("/api/v1/plaza")).json()["code"] == 0
    resp = await client.put(
        f"/api/v1/plaza/{share['id']}", json={"title": "开关关闭编辑"}, headers=admin_headers
    )
    assert resp.json()["code"] == 3002
    assert (await client.delete(f"/api/v1/plaza/{share['id']}", headers=admin_headers)).json()["code"] == 3002

    await _set_switch(plaza=True)
    assert (await client.delete(f"/api/v1/plaza/{share['id']}", headers=admin_headers)).json()["code"] == 0


@pytest.mark.asyncio
async def test_plaza_comments_blocked_when_removed(client, admin_headers, user_headers):
    """广场内容下架后评论随内容隐藏且不可再评（作者 / admin 仍可读）。"""
    share = await _create_share(client, user_headers)
    sid = share["id"]
    resp = await client.post(
        "/api/v1/comments",
        json={"target_type": "plaza_post", "target_id": sid, "content": "先占个楼"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    assert (await client.delete(f"/api/v1/plaza/{sid}", headers=user_headers)).json()["code"] == 0

    assert (await client.get(f"/api/v1/comments?target_type=plaza_post&target_id={sid}")).json()["code"] == 3001
    other = await _user_headers(client, "coder2@pigeonoj.dev")
    assert (
        await client.get(
            f"/api/v1/comments?target_type=plaza_post&target_id={sid}", headers=other
        )
    ).json()["code"] == 3001

    assert (
        await client.get(
            f"/api/v1/comments?target_type=plaza_post&target_id={sid}", headers=user_headers
        )
    ).json()["data"]["total"] == 1
    resp = await client.post(
        "/api/v1/comments",
        json={"target_type": "plaza_post", "target_id": sid, "content": "下架了还评"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 3002


@pytest.mark.asyncio
async def test_plaza_update(client, admin_headers, user_headers):
    """owner 编辑分享：字段可选；非 owner / removed 按契约拒绝。"""
    share = await _create_share(client, user_headers)
    sid = share["id"]

    resp = await client.put(
        f"/api/v1/plaza/{sid}",
        json={"title": "  改个标题  ", "description": "改后内容"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    data = resp.json()["data"]
    assert data["title"] == "改个标题"
    assert data["description"] == "改后内容"

    resp = await client.put(
        f"/api/v1/plaza/{sid}", json={"description": "补充说明"}, headers=user_headers
    )
    assert resp.json()["data"]["description"] == "补充说明"

    other = await _user_headers(client, "coder2@pigeonoj.dev")
    assert (
        await client.put(f"/api/v1/plaza/{sid}", json={"title": "别人改"}, headers=other)
    ).json()["code"] == 2003
    assert (
        await client.put(f"/api/v1/plaza/{sid}", json={"title": "admin 改"}, headers=admin_headers)
    ).json()["code"] == 2003

    assert (await client.delete(f"/api/v1/plaza/{sid}", headers=user_headers)).json()["code"] == 0
    assert (
        await client.put(f"/api/v1/plaza/{sid}", json={"title": "下架后改"}, headers=user_headers)
    ).json()["code"] == 3002