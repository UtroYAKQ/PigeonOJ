"""组织预设题单 + 团队一键导入集成测试（docs/contracts.md §8 / §6.4）。

覆盖：
- 组织题单创建 / 编排内容边界（本组织题 ∪ 全站公开题）/ 成员可见 / 管理员管理；
- 团队导入双门（团队管理 + 来源组织管理员）、同组织约束、来源标注与重复导入；
- 导入整体回退：源题单含不可引用题目时不落任何团队题单。
"""
from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime, timezone

import httpx
from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models.problem import Problem
from app.models.problem_set import ProblemSet, ProblemSetItem
from app.models.team import Team, TeamMember
from app.models.user import Role, User, UserRole

from .conftest import api_login, create_org, register_user


async def _login_headers(client: httpx.AsyncClient, email: str) -> dict[str, str]:
    await register_user(client, email)
    token = await api_login(client, email, "Pass@123")
    return {"Authorization": f"Bearer {token}"}


async def _user_id(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    resp = await client.get("/api/v1/users/me", headers=headers)
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]["id"]


async def _org_admin_headers(
    client: httpx.AsyncClient, email: str, org_name: str
) -> tuple[dict[str, str], str]:
    """注册用户 → 站点 admin 建组织并任命其为组织管理员 → (headers, org_id)。"""
    headers = await _login_headers(client, email)
    uid = await _user_id(client, headers)
    org_id = await create_org(client, org_name, [uid])
    return headers, org_id


async def _seed_problem(
    title: str,
    *,
    owner_email: str,
    org_id: str | None = None,
    visibility: str | None = None,
    status: str = "published",
) -> str:
    """直插题目（published 带 verified_at；组织题 visibility=org_visible）。"""
    async with SessionLocal() as db:
        owner_id = (
            await db.execute(select(User.id).where(User.email == owner_email))
        ).scalar_one()
        problem = Problem(
            title=title,
            background="B",
            description="D",
            input_description="I",
            output_description="O",
            owner_id=owner_id,
            org_id=uuid_mod.UUID(org_id) if org_id else None,
            visibility=visibility or ("org_visible" if org_id else "public"),
            status=status,
            verified_at=datetime.now(timezone.utc) if status == "published" else None,
        )
        db.add(problem)
        await db.commit()
        return str(problem.id)


async def _create_team(
    client: httpx.AsyncClient, headers: dict[str, str], org_id: str, name: str
) -> str:
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/teams",
        json={"name": name, "visibility": "public"},
        headers=headers,
    )
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]["id"]


async def _create_org_set(
    client: httpx.AsyncClient, headers: dict[str, str], org_id: str, title: str
) -> str:
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/problem-sets",
        json={"title": title},
        headers=headers,
    )
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]["id"]


async def _put_items(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    org_id: str,
    set_id: str,
    problem_ids: list[str],
) -> dict:
    return (
        await client.put(
            f"/api/v1/orgs/{org_id}/problem-sets/{set_id}/items",
            json={
                "items": [
                    {"problem_id": problem_id, "sort_order": index}
                    for index, problem_id in enumerate(problem_ids)
                ]
            },
            headers=headers,
        )
    ).json()


async def _grant_team_admin(team_id: str, user_email: str) -> None:
    """直插在册成员 + team_admin 角色（非组织管理员，用于导入权限负例）。"""
    async with SessionLocal() as db:
        user_id = (
            await db.execute(select(User.id).where(User.email == user_email))
        ).scalar_one()
        role_id = (
            await db.execute(select(Role.id).where(Role.code == "team_admin"))
        ).scalar_one()
        db.add(
            TeamMember(
                team_id=uuid_mod.UUID(team_id),
                user_id=user_id,
                status="active",
            )
        )
        db.add(
            UserRole(
                user_id=user_id,
                role_id=role_id,
                scope="team",
                object_id=uuid_mod.UUID(team_id),
            )
        )
        await db.commit()


async def _create_orgless_team(owner_email: str, name: str) -> str:
    """直插无归属组织团队 + 创建者角色（用于「团队未归属组织」负例）。"""
    async with SessionLocal() as db:
        user_id = (
            await db.execute(select(User.id).where(User.email == owner_email))
        ).scalar_one()
        role_id = (
            await db.execute(select(Role.id).where(Role.code == "team_creator"))
        ).scalar_one()
        team = Team(
            name=name,
            creator_id=user_id,
            visibility="private",
            status="active",
            org_id=None,
        )
        db.add(team)
        await db.flush()
        db.add(
            TeamMember(team_id=team.id, user_id=user_id, status="active")
        )
        db.add(
            UserRole(
                user_id=user_id,
                role_id=role_id,
                scope="team",
                object_id=team.id,
            )
        )
        await db.commit()
        return str(team.id)


async def test_org_problem_set_content_scope_and_permissions(
    client: httpx.AsyncClient,
) -> None:
    email = "org-set-a@pigeonoj.dev"
    headers, org_id = await _org_admin_headers(client, email, "组织-题单边界-A")
    uid = await _user_id(client, headers)

    org_problem = await _seed_problem(
        "本组织题", owner_email=email, org_id=org_id
    )
    site_problem = await _seed_problem(
        "全站公开题", owner_email="admin@pigeonoj.dev"
    )
    private_problem = await _seed_problem(
        "全站私有题",
        owner_email="admin@pigeonoj.dev",
        visibility="private",
    )
    other_org_id = await create_org(client, "组织-题单边界-B", [uid])
    other_problem = await _seed_problem(
        "他组织题", owner_email=email, org_id=other_org_id
    )

    set_id = await _create_org_set(client, headers, org_id, "组织预设题单")
    detail = (
        await client.get(
            f"/api/v1/orgs/{org_id}/problem-sets/{set_id}", headers=headers
        )
    ).json()
    assert detail["code"] == 0, detail
    assert detail["data"]["visibility"] == "org_visible"
    assert detail["data"]["org_id"] == org_id
    assert detail["data"]["can_manage"] is True

    ok = await _put_items(
        client, headers, org_id, set_id, [org_problem, site_problem]
    )
    assert ok["code"] == 0, ok

    other = await _put_items(client, headers, org_id, set_id, [other_problem])
    assert other["code"] == 1001, other
    private = await _put_items(client, headers, org_id, set_id, [private_problem])
    assert private["code"] == 1001, private

    detail = (
        await client.get(
            f"/api/v1/orgs/{org_id}/problem-sets/{set_id}", headers=headers
        )
    ).json()["data"]
    assert [item["problem_id"] for item in detail["items"]] == [
        org_problem,
        site_problem,
    ]
    assert detail["items"][0]["org_id"] == org_id
    assert all(item["submission_count"] is None and item["accepted_count"] is None for item in detail["items"])

    outsider_headers = await _login_headers(client, "org-set-outsider@pigeonoj.dev")
    outsider = await client.get(
        f"/api/v1/orgs/{org_id}/problem-sets", headers=outsider_headers
    )
    assert outsider.json()["code"] == 2003, outsider.text

    archived = await client.post(
        f"/api/v1/orgs/{org_id}/problem-sets/{set_id}/archive",
        headers=headers,
    )
    assert archived.json()["code"] == 0, archived.text

    member_list = await client.get(
        f"/api/v1/orgs/{org_id}/problem-sets", headers=headers
    )
    assert all(item["id"] != set_id for item in member_list.json()["data"]["items"])
    admin_list = await client.get(
        f"/api/v1/orgs/{org_id}/problem-sets?status=archived", headers=headers
    )
    assert any(item["id"] == set_id for item in admin_list.json()["data"]["items"])

    member = await _login_headers(client, "archived-org-member@pigeonoj.dev")
    member_id = await _user_id(client, member)
    joined = await client.post(f"/api/v1/orgs/{org_id}/members", headers=headers,
                               json={"user_ids": [member_id]})
    assert joined.json()["code"] == 0, joined.text
    base = f"/api/v1/orgs/{org_id}/problem-sets"
    filtered = await client.get(f"{base}?status=archived", headers=member)
    assert all(item["id"] != set_id for item in filtered.json()["data"]["items"])
    assert (await client.get(f"{base}/{set_id}", headers=member)).json()["code"] == 2003
    assert (await client.get(f"{base}/{set_id}", headers=headers)).json()["code"] == 0
    assert (await client.get(f"/api/v1/orgs/{other_org_id}/problem-sets/{set_id}", headers=headers)).json()["code"] == 3001
    assert (await client.get(f"/api/v1/problems/{site_problem}", headers=member)).json()["code"] == 0

    # No restore endpoint; simulate reactivation to pin lifecycle semantics.
    async with SessionLocal() as db:
        row = await db.get(ProblemSet, uuid_mod.UUID(set_id))
        row.status = "active"
        await db.commit()
    assert (await client.get(f"{base}/{set_id}", headers=member)).json()["code"] == 0


async def test_team_import_org_problem_set_marks_source_and_dedupes(
    client: httpx.AsyncClient,
) -> None:
    email = "org-import-a@pigeonoj.dev"
    headers, org_id = await _org_admin_headers(client, email, "组织-导入-A")
    org_problem = await _seed_problem("组织题", owner_email=email, org_id=org_id)
    site_problem = await _seed_problem("公开题", owner_email="admin@pigeonoj.dev")
    set_id = await _create_org_set(client, headers, org_id, "导入模板")
    assert (
        await _put_items(client, headers, org_id, set_id, [org_problem, site_problem])
    )["code"] == 0
    team_id = await _create_team(client, headers, org_id, "导入目标团队")

    resp = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets/import",
        json={"org_id": org_id, "set_id": set_id},
        headers=headers,
    )
    body = resp.json()
    assert body["code"] == 0, body
    imported = body["data"]
    assert imported["team_id"] == team_id
    assert imported["source_org_id"] == org_id
    assert imported["source_set_id"] == set_id
    assert imported["source_org_name"] == "组织-导入-A"
    assert imported["item_count"] == 2

    listed = await client.get(
        f"/api/v1/teams/{team_id}/problem-sets", headers=headers
    )
    assert any(
        item["id"] == imported["id"] and item["source_org_name"] == "组织-导入-A"
        for item in listed.json()["data"]["items"]
    )

    duplicated = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets/import",
        json={"org_id": org_id, "set_id": set_id},
        headers=headers,
    )
    assert duplicated.json()["code"] == 3003, duplicated.text


async def test_team_import_requires_org_admin_and_same_org(
    client: httpx.AsyncClient, admin_headers,
) -> None:
    email = "org-import-b@pigeonoj.dev"
    headers, org_id = await _org_admin_headers(client, email, "组织-导入-B")
    problem = await _seed_problem("组织题-B", owner_email=email, org_id=org_id)
    set_id = await _create_org_set(client, headers, org_id, "导入模板-B")
    assert (await _put_items(client, headers, org_id, set_id, [problem]))["code"] == 0
    team_id = await _create_team(client, headers, org_id, "导入目标团队-B")

    # Site governance alone does not confer team teaching duties.
    response = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets/import",
        json={"org_id": org_id, "set_id": set_id},
        headers=admin_headers,
    )
    assert response.json()["code"] == 2003

    member_email = "team-admin-only@pigeonoj.dev"
    await register_user(client, member_email)
    await _grant_team_admin(team_id, member_email)
    member_token = await api_login(client, member_email, "Pass@123")
    member_headers = {"Authorization": f"Bearer {member_token}"}
    denied = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets/import",
        json={"org_id": org_id, "set_id": set_id},
        headers=member_headers,
    )
    assert denied.json()["code"] == 2003, denied.text

    uid = await _user_id(client, headers)
    other_org_id = await create_org(client, "组织-导入-C", [uid])
    other_problem = await _seed_problem(
        "组织题-C", owner_email=email, org_id=other_org_id
    )
    other_set_id = await _create_org_set(client, headers, other_org_id, "导入模板-C")
    assert (
        await _put_items(client, headers, other_org_id, other_set_id, [other_problem])
    )["code"] == 0
    cross = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets/import",
        json={"org_id": other_org_id, "set_id": other_set_id},
        headers=headers,
    )
    assert cross.json()["code"] == 1001, cross.text

    orgless_team_id = await _create_orgless_team(email, "无组织团队")
    orgless = await client.post(
        f"/api/v1/teams/{orgless_team_id}/problem-sets/import",
        json={"org_id": org_id, "set_id": set_id},
        headers=headers,
    )
    assert orgless.json()["code"] == 1001, orgless.text


async def test_team_import_all_or_nothing_on_unpublished_problem(
    client: httpx.AsyncClient,
) -> None:
    email = "org-import-d@pigeonoj.dev"
    headers, org_id = await _org_admin_headers(client, email, "组织-导入-D")
    valid = await _seed_problem("有效题", owner_email=email, org_id=org_id)
    archived = await _seed_problem(
        "归档题", owner_email=email, org_id=org_id, status="archived"
    )
    set_id = await _create_org_set(client, headers, org_id, "含归档题模板")
    assert (await _put_items(client, headers, org_id, set_id, [valid]))["code"] == 0

    async with SessionLocal() as db:
        uid = (
            await db.execute(select(User.id).where(User.email == email))
        ).scalar_one()
        db.add(
            ProblemSetItem(
                problem_set_id=uuid_mod.UUID(set_id),
                problem_id=uuid_mod.UUID(archived),
                sort_order=1,
                added_by=uid,
            )
        )
        await db.commit()

    team_id = await _create_team(client, headers, org_id, "整体回退团队")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets/import",
        json={"org_id": org_id, "set_id": set_id},
        headers=headers,
    )
    assert resp.json()["code"] == 1001, resp.text
    assert "归档题" in resp.json()["message"]

    async with SessionLocal() as db:
        count = await db.scalar(
            select(func.count())
            .select_from(ProblemSet)
            .where(
                ProblemSet.team_id == uuid_mod.UUID(team_id),
                ProblemSet.source_set_id == uuid_mod.UUID(set_id),
            )
        )
        assert count == 0
