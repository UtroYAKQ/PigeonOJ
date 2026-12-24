"""错题本列表回归：关键字和分页下推数据库，失权收藏保留锁定摘要。"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

from app.core.database import SessionLocal
from app.models.problem import UserProblemBookmark
from app.models.user import User

from .test_judge_dispatch import _seed_problem_with_case


@pytest.mark.asyncio
async def test_bookmarks_keyword_and_pagination(
    client, admin_headers, user_headers, fake_storage
) -> None:
    p1 = await _seed_problem_with_case(fake_storage)
    p2 = await _seed_problem_with_case(fake_storage)
    async with SessionLocal() as db:
        await db.execute(
            text("UPDATE problems SET title = :title WHERE id = :pid"),
            {"title": "Alpha 收藏", "pid": uuid.UUID(p1)},
        )
        await db.execute(
            text("UPDATE problems SET title = :title WHERE id = :pid"),
            {"title": "Beta 收藏", "pid": uuid.UUID(p2)},
        )
        await db.commit()

    for pid in (p1, p2):
        resp = await client.post(f"/api/v1/problems/{pid}/bookmark", headers=user_headers)
        assert resp.json()["code"] == 0, resp.text

    first_page = await client.get(
        "/api/v1/problems/bookmarks?page=1&page_size=1", headers=user_headers
    )
    data = first_page.json()["data"]
    assert data["total"] == 2
    assert len(data["items"]) == 1

    filtered = await client.get(
        "/api/v1/problems/bookmarks?keyword=Alpha", headers=user_headers
    )
    filtered_data = filtered.json()["data"]
    assert filtered_data["total"] == 1
    assert filtered_data["items"][0]["id"] == p1


@pytest.mark.asyncio
async def test_bookmark_list_locks_invisible_private_problem(
    client, admin_headers, user_headers, fake_storage
) -> None:
    pid = await _seed_problem_with_case(fake_storage)
    async with SessionLocal() as db:
        admin_id = (
            await db.execute(select(User).where(User.email == "admin@pigeonoj.dev"))
        ).scalar_one().id
        user_id = (
            await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))
        ).scalar_one().id
        await db.execute(
            text("UPDATE problems SET visibility = 'private', owner_id = :owner WHERE id = :pid"),
            {"owner": admin_id, "pid": uuid.UUID(pid)},
        )
        db.add(UserProblemBookmark(user_id=user_id, problem_id=uuid.UUID(pid)))
        await db.commit()

    resp = await client.get("/api/v1/problems/bookmarks", headers=user_headers)
    data = resp.json()["data"]
    assert data["total"] == 1
    assert data["items"][0]["id"] == pid
    assert data["items"][0]["locked"] is True
    assert data["items"][0]["title"] is None
    assert set(data["items"][0]) == {"id", "title", "locked"}
    removed = await client.delete(f"/api/v1/problems/{pid}/bookmark", headers=user_headers)
    assert removed.json()["code"] == 0