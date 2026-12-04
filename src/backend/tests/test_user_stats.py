"""个人中心统计 / 最近提交分页 / 题目豁免入口回归。"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

from app.core.database import SessionLocal
from app.models.org import Organization
from app.models.problem import UserProblemBookmark
from app.models.user import User, UserRole

from .test_judge_dispatch import _seed_problem_with_case

ORG_MEMBER_ROLE_ID = uuid.UUID("88888888-8888-8888-8888-888888888888")


async def _user_id(email: str) -> uuid.UUID:
    async with SessionLocal() as db:
        return (await db.execute(select(User).where(User.email == email))).scalar_one().id


async def _add_submission(
    user_id: uuid.UUID,
    problem_id: str,
    status: str,
    language: str = "python3.12",
) -> None:
    async with SessionLocal() as db:
        await db.execute(
            text(
                "INSERT INTO submissions "
                "(id, user_id, problem_id, language, code, status, submit_type, context_type) "
                "VALUES (:id, :uid, :pid, :lang, 'print(1)', :status, 'practice', 'global')"
            ),
            {
                "id": uuid.uuid4(),
                "uid": user_id,
                "pid": uuid.UUID(problem_id),
                "lang": language,
                "status": status,
            },
        )
        await db.commit()


@pytest.mark.asyncio
async def test_my_stats_summary_and_activity(client, user_headers, fake_storage) -> None:
    pid = await _seed_problem_with_case(fake_storage)
    uid = await _user_id("user@pigeonoj.dev")
    await _add_submission(uid, pid, "accepted", "python3.12")
    await _add_submission(uid, pid, "wrong_answer", "cpp17")

    resp = await client.get("/api/v1/users/me/stats", headers=user_headers)
    body = resp.json()
    assert body["code"] == 0, body
    data = body["data"]
    summary = data["summary"]
    assert summary["solved_problems"] == 1
    assert summary["total_submissions"] == 2
    assert summary["accepted_submissions"] == 1
    assert summary["pass_rate"] == 50.0
    assert summary["active_days"] == 1
    assert summary["bookmark_count"] == 0
    assert summary["contest_count"] == 0
    assert len(data["activity"]) == 1
    assert data["activity"][0]["submissions"] == 2
    assert data["activity"][0]["accepted"] == 1
    assert {item["language"] for item in data["language_stats"]} == {"python3.12", "cpp17"}

    # 二次请求走缓存，结果应保持一致
    again = await client.get("/api/v1/users/me/stats", headers=user_headers)
    assert again.json()["data"] == data


@pytest.mark.asyncio
async def test_my_submissions_pagination(client, user_headers, fake_storage) -> None:
    pid = await _seed_problem_with_case(fake_storage)
    uid = await _user_id("user@pigeonoj.dev")
    for status in ("accepted", "wrong_answer", "wrong_answer"):
        await _add_submission(uid, pid, status)

    first = await client.get(
        "/api/v1/users/me/submissions?page=1&page_size=2", headers=user_headers
    )
    data = first.json()["data"]
    assert data["total"] == 3
    assert data["page"] == 1
    assert data["page_size"] == 2
    assert len(data["items"]) == 2
    assert all(item["problem_id"] == pid for item in data["items"])

    second = await client.get(
        "/api/v1/users/me/submissions?page=2&page_size=2", headers=user_headers
    )
    second_data = second.json()["data"]
    assert len(second_data["items"]) == 1


@pytest.mark.asyncio
async def test_my_entered_problem_requires_submission(
    client, user_headers, fake_storage
) -> None:
    pid = await _seed_problem_with_case(fake_storage)
    admin_id = await _user_id("admin@pigeonoj.dev")
    uid = await _user_id("user@pigeonoj.dev")

    async with SessionLocal() as db:
        # 变成只有管理者可见的私有题
        await db.execute(
            text("UPDATE problems SET visibility = 'private', owner_id = :owner WHERE id = :pid"),
            {"owner": admin_id, "pid": uuid.UUID(pid)},
        )
        await db.commit()

    denied = await client.get(f"/api/v1/users/me/problems/{pid}", headers=user_headers)
    assert denied.json()["code"] == 3001

    await _add_submission(uid, pid, "accepted")

    allowed = await client.get(f"/api/v1/users/me/problems/{pid}", headers=user_headers)
    body = allowed.json()
    assert body["code"] == 0, body
    assert body["data"]["id"] == pid

@pytest.mark.asyncio
async def test_entered_org_problem_requires_current_membership(
    client, user_headers, fake_storage
) -> None:
    pid = await _seed_problem_with_case(fake_storage)
    admin_id = await _user_id("admin@pigeonoj.dev")
    uid = await _user_id("user@pigeonoj.dev")

    async with SessionLocal() as db:
        org = Organization(name=f"Org-{uuid.uuid4().hex[:8]}", created_by=admin_id)
        db.add(org)
        await db.flush()
        org_id = org.id
        await db.execute(
            text(
                "UPDATE problems SET org_id = :oid, visibility = 'org_visible', "
                "owner_id = :owner WHERE id = :pid"
            ),
            {"oid": org_id, "owner": admin_id, "pid": uuid.UUID(pid)},
        )
        db.add(UserProblemBookmark(user_id=uid, problem_id=uuid.UUID(pid)))
        await db.commit()

    # 有收藏但已不在组织：组织成员门仍拦截
    denied = await client.get(f"/api/v1/users/me/problems/{pid}", headers=user_headers)
    assert denied.json()["code"] == 3001

    async with SessionLocal() as db:
        db.add(
            UserRole(
                user_id=uid,
                role_id=ORG_MEMBER_ROLE_ID,
                scope="org",
                object_id=org_id,
            )
        )
        await db.commit()

    allowed = await client.get(f"/api/v1/users/me/problems/{pid}", headers=user_headers)
    assert allowed.json()["code"] == 0, allowed.text