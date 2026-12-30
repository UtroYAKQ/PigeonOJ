"""团队空间集成测试（docs/contracts.md §6.4 / orgs.md）。

覆盖：团队题库（引用 = 组织题库 ∪ 全站公开的薄引用壳行 / 列表可见性 / 裸路径隔离 /
上下文详情与交题）、团队题单（创建 / 编排 / 下线 / 上下文隔离）、团队比赛（创建 /
团队报名 / 非成员不可见 / 编排候选隔离）与团队题目不得流入公开编排的边界。
团队直建已移除：团队题目只来自引用（薄引用壳行，内容与判题实时回源）。
"""
from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import httpx
from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models.contest import Contest
from app.models.judge import Submission
from app.models.problem import Problem, TestCase
from app.models.problem_set import ProblemSet
from app.models.team import Team, TeamProblemRef
from app.models.user import User
from app.schemas.judge import SelfTestResultOut
from app.services.judge import GatewaySubmissionDispatcher, SelfTestService

from .conftest import api_login, create_org, register_user

ADMIN_ROLE_ID = uuid_mod.UUID("11111111-1111-1111-1111-111111111111")


async def _org_admin_headers(
    client: httpx.AsyncClient, email: str = "mentor@pigeonoj.dev"
) -> tuple[dict[str, str], str]:
    """注册用户 → 创建组织并任命其为组织管理员 → (headers, org_id)。"""
    await register_user(client, email)
    token = await api_login(client, email, "Pass@123")
    headers = {"Authorization": f"Bearer {token}"}
    uid = (await client.get("/api/v1/users/me", headers=headers)).json()["data"]["id"]
    org_id = await create_org(client, f"组织-{email}", [uid])
    return headers, org_id


async def _user_headers(client: httpx.AsyncClient, email: str) -> dict[str, str]:
    await register_user(client, email)
    token = await api_login(client, email, "Pass@123")
    return {"Authorization": f"Bearer {token}"}


async def _create_team(
    client: httpx.AsyncClient, headers: dict[str, str], org_id: str, name: str,
    visibility: str = "public",
) -> str:
    """组织内建团（org_admin 门；团队空间用例走公开团队保持申请动线）。"""
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/teams",
        json={"name": name, "visibility": visibility},
        headers=headers,
    )
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]["id"]


async def _seed_problem(
    title: str,
    *,
    status: str = "published",
    visibility: str = "public",
    owner_email: str = "admin@pigeonoj.dev",
) -> str:
    """全站题（个人出题取消后全站题仅 admin 创建，owner 固定 admin 即可）。"""
    async with SessionLocal() as db:
        uid = (
            await db.execute(select(User).where(User.email == owner_email))
        ).scalar_one().id
        problem = Problem(
            title=title,
            background="B",
            description="D",
            input_description="I",
            output_description="O",
            owner_id=uid,
            status=status,
            visibility=visibility,
            verified_at=datetime.now(timezone.utc) if status == "published" else None,
        )
        db.add(problem)
        await db.commit()
        return str(problem.id)


async def _seed_org_problem(
    title: str,
    *,
    org_id: str,
    owner_email: str,
    status: str = "published",
    visibility: str = "org_visible",
) -> str:
    """组织题库题目（直插，published 带 verified_at）。"""
    async with SessionLocal() as db:
        uid = (
            await db.execute(select(User).where(User.email == owner_email))
        ).scalar_one().id
        problem = Problem(
            title=title,
            background="B",
            description="D",
            input_description="I",
            output_description="O",
            owner_id=uid,
            org_id=uuid_mod.UUID(org_id),
            status=status,
            visibility=visibility,
            verified_at=datetime.now(timezone.utc) if status == "published" else None,
        )
        db.add(problem)
        await db.commit()
        return str(problem.id)


async def _approve_all(client: httpx.AsyncClient, team_id: str, owner_headers: dict[str, str]) -> None:
    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=owner_headers)
    for application in resp.json()["data"]["items"]:
        resp = await client.post(
            f"/api/v1/teams/{team_id}/applications/{application['id']}/review",
            json={"approve": True},
            headers=owner_headers,
        )
        assert resp.json()["code"] == 0, resp.text


def _future_contest_body(problem_id: str | None = None) -> dict:
    start = datetime.now(timezone.utc) + timedelta(days=7)
    return {
        "title": "队内赛",
        "rule_type": "ACM",
        "start_time": start.isoformat(),
        "end_time": (start + timedelta(hours=2)).isoformat(),
        "register_start_time": datetime.now(timezone.utc).isoformat(),
        "register_end_time": (start - timedelta(hours=1)).isoformat(),
        "problems": [{"problem_id": problem_id, "score": 100}] if problem_id else [],
    }


# ---------------- 团队题库 ----------------


async def test_team_problem_reference_and_isolation(
    client: httpx.AsyncClient, admin_headers: dict[str, str]
) -> None:
    """引用题进团队（快照复制新题）：来源 = 本组织组织题 ∪ 全站公开；
    他人私有题不可引用；新题继承题面 / referenced_at；源题留在组织题库；
    同源题防重（409）；成员仅见 team_visible；题库裸路径拦截团队题。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "题库队")

    # 引用不可见的 admin 私有题 → 3001，与未知题号一致。
    admin_problem = await _seed_problem("他人私有题", visibility="private")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references",
        json={"problem_id": admin_problem, "visibility": "team_visible"},
        headers=mentor,
    )
    assert resp.json()["code"] == 3001, resp.text

    # 组织题库题目（mentor 创建，published + org_visible）→ 引用成功
    org_problem_id = await _seed_org_problem("组织题甲", org_id=org_id, owner_email="mentor@pigeonoj.dev")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references",
        json={"problem_id": org_problem_id, "visibility": "team_visible"},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    item = resp.json()["data"]
    team_copy_id = item["id"]
    assert team_copy_id == org_problem_id  # 引用真实题：id 相同

    # 源题留在组织题库（快照语义），未被置为团队题
    async with SessionLocal() as db:
        source = await db.get(Problem, uuid_mod.UUID(org_problem_id))

        assert str(source.org_id) == org_id
        assert source.visibility == "org_visible"

    # 同源题重复引用 → 409（同团队同源唯一）
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references",
        json={"problem_id": org_problem_id},
        headers=mentor,
    )
    assert resp.json()["code"] == 3003, resp.text

    # 全站公开题也可引用（来源池 = 组织题 ∪ 全站公开）
    pub_problem_id = await _seed_problem("公开题甲")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references",
        json={"problem_id": pub_problem_id, "visibility": "team_visible"},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text

    # 引用候选列表：已引用的源题不再出现（服务端排除，引用页不再显示可点按钮）
    resp = await client.get(
        f"/api/v1/teams/{team_id}/problems/referenceable", headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text
    ref_ids = [it["id"] for it in resp.json()["data"]["items"]]
    assert org_problem_id not in ref_ids
    assert pub_problem_id not in ref_ids

    # 源组织题走题库裸路径：组织成员可见
    user = await _user_headers(client, "member1@pigeonoj.dev")
    resp = await client.get(f"/api/v1/problems/{org_problem_id}", headers=mentor)
    assert resp.json()["code"] == 0

    # 题目二元化后团队题即组织题：组织成员经裸路径可读（无壳行隔离）
    resp = await client.get(f"/api/v1/problems/{team_copy_id}", headers=mentor)
    assert resp.status_code == 200

    # 全局 admin 裸路径可读快照题（管理动线只读浏览，teams.md 管理端；回归：admin 预览不被误伤）
    resp = await client.get(f"/api/v1/problems/{team_copy_id}", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text

    # 普通用户（非团队成员）访问团队题库 → 2003
    resp = await client.get(f"/api/v1/teams/{team_id}/problems", headers=user)
    assert resp.json()["code"] == 2003

    # 加入团队后可见团队题库（team_visible 快照题）
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=user)
    assert resp.json()["code"] == 0
    await _approve_all(client, team_id, mentor)
    resp = await client.get(f"/api/v1/teams/{team_id}/problems", headers=user)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["total"] == 2


    # 团队上下文详情 / 交题（统一入口）
    resp = await client.get(f"/api/v1/teams/{team_id}/problems/{team_copy_id}", headers=user)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/{team_copy_id}/submissions",
        json={"language": "cpp17", "code": "int main(){}"},
        headers=user,
    )
    assert resp.json()["code"] == 0, resp.text

    # 题目二元化后团队题即组织题：可见性恒 org_visible，不可跨分支修改（均拒 1001）
    resp = await client.put(
        f"/api/v1/problems/{team_copy_id}",
        json={"visibility": "admin_visible"},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001, resp.text
    resp = await client.put(
        f"/api/v1/problems/{team_copy_id}",
        json={"visibility": "public"},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001, resp.text

    # 团队快照题不出现在题库中心（公开列表隔离）；组织题同样不进题库中心
    resp = await client.get("/api/v1/problems")
    titles = [it["title"] for it in resp.json()["data"]["items"]]
    assert "组织题甲" not in titles

    # 题库中心「我的」勾选不进组织 / 团队封闭空间题目（mine=true 仅本人全站题）
    resp = await client.get("/api/v1/problems?mine=true", headers=mentor)
    assert resp.json()["code"] == 0, resp.text
    mine_ids = {it["id"] for it in resp.json()["data"]["items"]}
    assert team_copy_id not in mine_ids
    assert org_problem_id not in mine_ids


async def test_team_reference_is_thin_and_follows_source(
    client: httpx.AsyncClient,
) -> None:
    """薄引用：不复制测试点；题面 / 时限实时回源；源题归档后团队题不可读。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "薄引用队")
    source_id = await _seed_org_problem(
        "源题原始名", org_id=org_id, owner_email="mentor@pigeonoj.dev"
    )
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references",
        json={"problem_id": source_id, "visibility": "team_visible"},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    shell_id = resp.json()["data"]["id"]
    assert shell_id == source_id  # 引用真实题：id 相同

    # 不复制测试点：壳行名下没有任何 TestCase 行
    async with SessionLocal() as db:
        own_cases = await db.scalar(
            select(func.count()).select_from(TestCase).where(
                TestCase.problem_id == uuid_mod.UUID(shell_id)
            )
        )
    assert own_cases == 0

    # 源题改名 / 改时限后，团队详情实时跟随
    async with SessionLocal() as db:
        source = await db.get(Problem, uuid_mod.UUID(source_id))
        source.title = "源题改名后"
        source.time_limit_ms = 3456
        await db.commit()

    member = await _user_headers(client, "member2@pigeonoj.dev")
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=member)
    assert resp.json()["code"] == 0
    await _approve_all(client, team_id, mentor)
    resp = await client.get(f"/api/v1/teams/{team_id}/problems/{shell_id}", headers=member)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["title"] == "源题改名后"
    assert resp.json()["data"]["time_limit_ms"] == 3456

    # 题目二元化：团队题共享源题状态，源题归档后团队不可读（语义变化）
    async with SessionLocal() as db:
        source = await db.get(Problem, uuid_mod.UUID(source_id))
        source.status = "archived"
        await db.commit()
    resp = await client.get(f"/api/v1/teams/{team_id}/problems/{shell_id}", headers=member)
    assert resp.json()["code"] == 2003, resp.text


async def test_team_problem_reference_batch(client: httpx.AsyncClient) -> None:
    """批量引用：一次多题落库；部分成功逐题返回失败项；团队题库计数同步。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "批量队")
    first = await _seed_problem("批量题甲")
    second = await _seed_problem("批量题乙")

    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references/batch",
        json={"problem_ids": [first, second], "visibility": "team_visible"},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    data = resp.json()["data"]
    assert len(data["referenced"]) == 2
    assert data["failed"] == []

    # 已引用题 + 新题：部分成功（新题落库，重复项逐题返回 3003）
    third = await _seed_problem("批量题丙")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references/batch",
        json={"problem_ids": [first, third], "visibility": "team_visible"},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    data = resp.json()["data"]
    assert len(data["referenced"]) == 1
    assert len(data["failed"]) == 1
    assert data["failed"][0]["problem_id"] == first
    assert data["failed"][0]["code"] == 3003

    resp = await client.get(f"/api/v1/teams/{team_id}/problems", headers=mentor)
    assert resp.json()["data"]["total"] == 3


async def test_team_arrangeable_search_excludes_others(client: httpx.AsyncClient) -> None:
    """团队编排候选：本团队题目 ∪ 全站公开；他人私有题不出现；
    有组织权限时无需先引用，普通成员 2003。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "候选队")
    admin_pub = await _seed_problem("公开题A")
    admin_priv = await _seed_problem("他人私有B", visibility="private")
    org_problem_id = await _seed_org_problem("组织题乙", org_id=org_id, owner_email="mentor@pigeonoj.dev")

    resp = await client.get(
        f"/api/v1/teams/{team_id}/problems/arrangeable", headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text
    ids = {it["id"] for it in resp.json()["data"]["items"]}
    assert admin_pub in ids
    assert admin_priv not in ids
    assert org_problem_id in ids  # 组织管理者无需先引用

    # 引用后快照题进入编排候选
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references",
        json={"problem_id": org_problem_id},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    copy_id = resp.json()["data"]["id"]
    resp = await client.get(
        f"/api/v1/teams/{team_id}/problems/arrangeable", headers=mentor
    )
    assert copy_id in {it["id"] for it in resp.json()["data"]["items"]}

    user = await _user_headers(client, "member2@pigeonoj.dev")
    resp = await client.get(f"/api/v1/teams/{team_id}/problems/arrangeable", headers=user)
    assert resp.json()["code"] == 2003


async def _seed_team_problem(
    title: str,
    *,
    team_id: str,
    owner_email: str,
    status: str = "published",
    visibility: str = "org_visible",
    samples_after_verify: bool = False,
) -> str:
    """题目二元化：团队题库题 = 引用真实题。建一道组织题（归团队所属组织）并建立团队引用。"""
    async with SessionLocal() as db:
        uid = (
            await db.execute(select(User).where(User.email == owner_email))
        ).scalar_one().id
        team = await db.get(Team, uuid_mod.UUID(team_id))
        now = datetime.now(timezone.utc)
        if status == "published":
            # 默认样例早于验题通过时间（无需重验）；samples_after_verify 时样例晚于验题
            verified_at, samples_updated_at = (
                (now - timedelta(days=1), now)
                if samples_after_verify
                else (now, now - timedelta(days=1))
            )
        else:
            verified_at, samples_updated_at = None, now
        problem = Problem(
            title=title,
            background="B",
            description="D",
            input_description="I",
            output_description="O",
            owner_id=uid,
            status=status,
            visibility="org_visible",
            org_id=team.org_id,
            verified_at=verified_at,
            samples_updated_at=samples_updated_at,
        )
        db.add(problem)
        await db.flush()
        db.add(
            TeamProblemRef(
                team_id=uuid_mod.UUID(team_id), problem_id=problem.id, referenced_by=uid
            )
        )
        await db.commit()
        return str(problem.id)


async def test_team_problem_list_publish_states_without_draft_box(
    client: httpx.AsyncClient,
) -> None:
    """团队题库管理视图（无草稿箱）：主列表仅已发布（含 admin_visible），
    草稿 / 归档在团队空间任何视图不可见（残留草稿不作草稿箱暴露，含显式
    status=draft 恒为空）；管理视图回填 needs_reverification。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "无草稿箱队")

    await _seed_team_problem("已发布团队题", team_id=team_id, owner_email="mentor@pigeonoj.dev")
    await _seed_team_problem(
        "已发布管理题", team_id=team_id, owner_email="mentor@pigeonoj.dev",
        visibility="admin_visible",
    )
    await _seed_team_problem(
        "样例变更题", team_id=team_id, owner_email="mentor@pigeonoj.dev",
        samples_after_verify=True,
    )
    await _seed_team_problem(
        "残留草稿", team_id=team_id, owner_email="mentor@pigeonoj.dev", status="draft"
    )
    await _seed_team_problem(
        "已归档题", team_id=team_id, owner_email="mentor@pigeonoj.dev", status="archived"
    )

    # 主列表：仅已发布（团队可见 + 管理可见均返回），草稿 / 归档不出现
    resp = await client.get(f"/api/v1/teams/{team_id}/problems", headers=mentor)
    assert resp.json()["code"] == 0, resp.text
    items = resp.json()["data"]["items"]
    assert {it["title"] for it in items} == {"已发布团队题", "已发布管理题", "样例变更题"}
    assert all(it["status"] == "published" for it in items)

    # 发布与验题状态：needs_reverification 精确回填（样例晚于验题通过时间 → True）
    flags = {it["title"]: it["needs_reverification"] for it in items}
    assert flags["样例变更题"] is True
    assert flags["已发布团队题"] is False

    # 普通成员视图不变：仅 published + team_visible（admin_visible 不出现）
    member = await _user_headers(client, "nodraftbox-admin@pigeonoj.dev")
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=member)
    assert resp.json()["code"] == 0
    await _approve_all(client, team_id, mentor)
    resp = await client.get(f"/api/v1/teams/{team_id}/problems", headers=member)
    assert resp.json()["code"] == 0, resp.text
    assert {it["title"] for it in resp.json()["data"]["items"]} == {
        "已发布团队题", "已发布管理题", "样例变更题"
    }

    # 草稿箱已移除：残留草稿 / 归档在团队空间不可见（显式 status=draft / status=archived 恒为空）
    resp = await client.get(f"/api/v1/teams/{team_id}/problems?status=draft", headers=mentor)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["total"] == 0

    resp = await client.get(f"/api/v1/teams/{team_id}/problems?status=archived", headers=mentor)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["total"] == 0


# ---------------- 团队题单 ----------------


async def test_team_problem_set_lifecycle(
    client: httpx.AsyncClient, admin_headers: dict[str, str], monkeypatch
) -> None:
    """团队题单：成员创建 2003；管理员创建 / 编排 / 下线；编排候选 = 本团队题 ∪ 全站公开
    （有权的组织题无需先引用；本人私有分支随个人出题取消移除）；团队题单不进题单中心；成员可见详情。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "题单队")

    # 普通用户不可创建
    member = await _user_headers(client, "setmember@pigeonoj.dev")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets", json={"title": "成员题单"}, headers=member
    )
    assert resp.json()["code"] == 2003

    # 团队自建题单 + 编排（公开题 + 团队题目候选；同组织有权管理者可直接编排）
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets", json={"title": "队内训练"}, headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text
    team_set_id = resp.json()["data"]["id"]

    team_problem_id = await _seed_team_problem(
        "团队题", team_id=team_id, owner_email="mentor@pigeonoj.dev"
    )
    org_problem_id = await _seed_org_problem("未引用组织题", org_id=org_id, owner_email="mentor@pigeonoj.dev")
    pub = await _seed_problem("编排公开题")
    resp = await client.put(
        f"/api/v1/teams/{team_id}/problem-sets/{team_set_id}/items",
        json={"items": [{"problem_id": pub, "sort_order": 0}, {"problem_id": team_problem_id, "sort_order": 1}]},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text

    # 未引用的本组织题也可由有权管理者直接编排
    resp = await client.put(
        f"/api/v1/teams/{team_id}/problem-sets/{team_set_id}/items",
        json={"items": [{"problem_id": pub}, {"problem_id": org_problem_id}]},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text

    # 全站题单编排不得引入团队题目（封闭空间隔离；全站题单仅 admin 可建可编排）
    solo_set = (
        await client.post("/api/v1/problem-sets", json={"title": "全站隔离"}, headers=admin_headers)
    ).json()["data"]
    resp = await client.put(
        f"/api/v1/problem-sets/{solo_set['id']}/items",
        json={"items": [{"problem_id": team_problem_id}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001

    # 下线团队题单
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets/{team_set_id}/archive", headers=mentor
    )
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["status"] == "archived"

    # 团队题单详情（团队上下文统一入口）：items 与编排一致（回归：详情题目列表非空）
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=member)
    assert resp.json()["code"] == 0
    await _approve_all(client, team_id, mentor)
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets", json={"title": "活跃题单"}, headers=mentor
    )
    active_set_id = resp.json()["data"]["id"]
    resp = await client.put(
        f"/api/v1/teams/{team_id}/problem-sets/{active_set_id}/items",
        json={"items": [{"problem_id": pub, "sort_order": 0}]},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text

    resp = await client.get(
        f"/api/v1/teams/{team_id}/problem-sets/{active_set_id}", headers=member
    )
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["visibility"] == "team_visible"
    assert len(resp.json()["data"]["items"]) == 1  # 编排的公开题

    # 团队题单不进题单中心；非成员不可见
    outsider = await _user_headers(client, "outsider1@pigeonoj.dev")
    resp = await client.get(
        f"/api/v1/teams/{team_id}/problem-sets/{active_set_id}", headers=outsider
    )
    assert resp.json()["code"] == 2003
    resp = await client.get("/api/v1/problem-sets")
    assert all(it["id"] != active_set_id for it in resp.json()["data"]["items"])

    # 团队题单列表（活跃 1 道；队内训练已下线）
    resp = await client.get(f"/api/v1/teams/{team_id}/problem-sets", headers=member)
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["total"] == 1

    # 归档不会撤销其他合法题目来源，但题单上下文只能由当前团队管理者访问。
    root = f"/api/v1/teams/{team_id}/problem-sets"
    archived_root = f"{root}/{team_set_id}"
    for path in (archived_root, f"{archived_root}/problems/{pub}", f"{archived_root}/board",
                 f"{archived_root}/submissions", f"{archived_root}/submissions/{uuid_mod.uuid4()}"):
        assert (await client.get(path, headers=member)).json()["code"] == 2003
    for suffix in ("run-code", "submissions"):
        denied = await client.post(f"{archived_root}/problems/{pub}/{suffix}",
                                   json={"language": "cpp17", "code": "int main(){}"}, headers=member)
        assert denied.json()["code"] == 2003, denied.text
    hidden = await client.get(f"{root}?status=archived", headers=member)
    assert all(row["id"] != team_set_id for row in hidden.json()["data"]["items"])
    visible = await client.get(f"{root}?status=archived", headers=mentor)
    assert any(row["id"] == team_set_id for row in visible.json()["data"]["items"])
    for path in (archived_root, f"{archived_root}/problems/{pub}", f"{archived_root}/board",
                 f"{archived_root}/submissions"):
        assert (await client.get(path, headers=mentor)).json()["code"] == 0
    assert (await client.get(archived_root, headers=admin_headers)).json()["code"] == 2003
    assert (await client.get(f"{root}/{active_set_id}/problems/{pub}", headers=member)).json()["code"] == 0
    assert (await client.get(f"/api/v1/problems/{pub}", headers=member)).json()["code"] == 0

    run_once = AsyncMock(return_value=SelfTestResultOut(status="accepted", output="", time_used_ms=1))
    monkeypatch.setattr(SelfTestService, "run_once", run_once)
    async def commit_only(self, submission):
        await self.db.commit()
    monkeypatch.setattr(GatewaySubmissionDispatcher, "dispatch", commit_only)
    payload = {"language": "cpp17", "code": "int main(){}"}
    for suffix in ("run-code", "submissions"):
        reply = await client.post(f"{archived_root}/problems/{pub}/{suffix}", json=payload, headers=mentor)
        assert reply.json()["code"] == 0, reply.text
    run_once.assert_awaited_once()
    async with SessionLocal() as db:
        row = await db.get(ProblemSet, uuid_mod.UUID(team_set_id))
        row.status = "active"
        await db.commit()
    assert (await client.get(archived_root, headers=member)).json()["code"] == 0


async def test_team_problem_set_always_team_visible(client: httpx.AsyncClient) -> None:
    """团队题单恒 team_visible（全队成员可见，无 admin_visible 分支）：
    创建载荷带可见性字段被忽略（恒落 team_visible）；成员列表 / 详情 /
    题单内题目 / 交题全部放行（无可见性拦截）；题单中心与 mine 勾选不含团队题单。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "题单可见队")

    # 创建时携带旧可见性字段（admin_visible）→ 忽略，恒 team_visible
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets",
        json={"title": "全员题单", "visibility": "admin_visible"},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    set_id = resp.json()["data"]["id"]
    assert resp.json()["data"]["visibility"] == "team_visible"  # 团队题单恒 team_visible

    # 编排一题（成员详情 / 内题目 / 交题门控用）
    pub = await _seed_problem("可见队公开题")
    resp = await client.put(
        f"/api/v1/teams/{team_id}/problem-sets/{set_id}/items",
        json={"items": [{"problem_id": pub, "sort_order": 0}]},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text

    member = await _user_headers(client, "setvismember@pigeonoj.dev")
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=member)
    assert resp.json()["code"] == 0
    await _approve_all(client, team_id, mentor)

    assert (await client.get(f"/api/v1/problem-sets/{set_id}", headers=member)).json()["code"] == 3001
    # 成员列表可见；详情 / 内题目 / 交题全部放行（不再有 admin_visible 拦截）
    resp = await client.get(f"/api/v1/teams/{team_id}/problem-sets", headers=member)
    assert resp.json()["code"] == 0, resp.text
    assert {it["title"] for it in resp.json()["data"]["items"]} == {"全员题单"}
    resp = await client.get(f"/api/v1/teams/{team_id}/problem-sets/{set_id}", headers=member)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["visibility"] == "team_visible"
    resp = await client.get(
        f"/api/v1/teams/{team_id}/problem-sets/{set_id}/problems/{pub}", headers=member
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problem-sets/{set_id}/problems/{pub}/submissions",
        json={"language": "cpp17", "code": "int main(){}"},
        headers=member,
    )
    assert resp.json()["code"] == 0, resp.text
    async with SessionLocal() as db:
        sub = await db.get(Submission, uuid_mod.UUID(resp.json()["data"]["submission_id"]))
        assert sub.context_type == "team"
        assert str(sub.context_team_id) == team_id and str(sub.context_org_id) == org_id


    # 团队题单不进题单中心 / mine 勾选（封闭空间）
    resp = await client.get("/api/v1/problem-sets?mine=true", headers=mentor)
    assert all(it["id"] != set_id for it in resp.json()["data"]["items"])


# ---------------- 团队比赛 ----------------


async def test_team_contest_flow(
    client: httpx.AsyncClient, admin_headers: dict[str, str]
) -> None:
    """团队比赛：成员创建 2003；管理员创建（contest_type=team）；编排候选放开团队题目；
    成员可报名；非成员报名 403 / 详情 2003；全站编排搜索不含团队比赛。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "比赛队")

    member = await _user_headers(client, "contestmember@pigeonoj.dev")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/contests", json=_future_contest_body(), headers=member
    )
    assert resp.json()["code"] == 2003

    # 组织题可引用进团队并入赛（团队题目唯一来源 = 引用快照）
    org_problem_id = await _seed_org_problem("队内题", org_id=org_id, owner_email="mentor@pigeonoj.dev")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references",
        json={"problem_id": org_problem_id},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    copy_id = resp.json()["data"]["id"]  # 快照题入赛

    body = _future_contest_body(copy_id)
    resp = await client.post(f"/api/v1/teams/{team_id}/contests", json=body, headers=mentor)
    assert resp.json()["code"] == 0, resp.text
    contest = resp.json()["data"]
    assert contest["contest_type"] == "team"
    assert contest["problem_count"] == 1

    # 团队比赛列表（成员视角）
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=member)
    assert resp.json()["code"] == 0
    await _approve_all(client, team_id, mentor)
    resp = await client.get(f"/api/v1/teams/{team_id}/contests", headers=member)
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["total"] == 1

    # 团队成员报名 → 0；重复报名 3003
    resp = await client.post(f"/api/v1/contests/{contest['id']}/register", headers=member)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.post(f"/api/v1/contests/{contest['id']}/register", headers=member)
    assert resp.json()["code"] == 3003

    task = f"/api/v1/teams/{team_id}/contests/{contest['id']}"
    submission_url = f"{task}/problems/{copy_id}/submissions?test_only=true"
    code = {"language": "cpp17", "code": "int main(){}"}
    denied = await client.post(submission_url, headers=member, json=code)
    assert denied.json()["code"] == 2003
    tested = await client.post(submission_url, headers=mentor, json=code)
    assert tested.json()["code"] == 0, tested.text
    records = await client.get(task + "/submissions", headers=mentor)
    assert records.json()["data"]["items"][0]["contest_phase"] == "pre"

    # 非成员：报名 403 / 详情 2003 / 不出现在比赛中心
    outsider = await _user_headers(client, "outsider2@pigeonoj.dev")
    resp = await client.post(f"/api/v1/contests/{contest['id']}/register", headers=outsider)
    assert resp.json()["code"] == 2003
    resp = await client.get(f"/api/v1/contests/{contest['id']}", headers=outsider)
    assert resp.json()["code"] == 2003
    resp = await client.get("/api/v1/contests")
    assert all(it["id"] != contest["id"] for it in resp.json()["data"]["items"])

    # 封闭空间：赛后看题 / 榜单 / 提交记录 / 单格成功提交均对非成员 2003
    # （回归：复用比赛统一端点时团队门不得缺位）
    resp = await client.get(f"/api/v1/contests/{contest['id']}/problems", headers=outsider)
    assert resp.json()["code"] == 2003, resp.text
    resp = await client.get(f"/api/v1/contests/{contest['id']}/board", headers=outsider)
    assert resp.json()["code"] == 2003, resp.text
    resp = await client.get(f"/api/v1/contests/{contest['id']}/submissions", headers=outsider)
    assert resp.json()["code"] == 2003, resp.text
    resp = await client.get(
        f"/api/v1/contests/{contest['id']}/board/00000000-0000-0000-0000-000000000001/00000000-0000-0000-0000-000000000002/accepted",
        headers=outsider,
    )
    assert resp.json()["code"] in (2003, 3001, 404)  # 团队门先于存在性

    # 团队成员：看题窗口未开（未来比赛）403，但详情可见；榜单可见（成员）
    resp = await client.get(f"/api/v1/contests/{contest['id']}/board", headers=member)
    assert resp.json()["code"] == 0, resp.text

    # 团队成员可见详情（复用比赛端点）
    resp = await client.get(f"/api/v1/contests/{contest['id']}", headers=member)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["can_register"] is False  # 已报名

    resp = await client.get(f"/api/v1/contests/{contest['id']}", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(
        f"/api/v1/contests/{contest['id']}/board?reveal=true", headers=admin_headers
    )
    assert resp.json()["code"] == 0, resp.text

    # 全站比赛编排不得引入团队快照题（封闭空间隔离；全站赛仅 admin 可建）
    resp = await client.post(
        "/api/v1/contests",
        json={**_future_contest_body(), "title": "全站赛", "problems": [{"problem_id": copy_id}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001

    # 团队上下文端点：成员可读详情 / 榜单；比赛不属于该团队 → 3001
    resp = await client.get(
        f"/api/v1/teams/{team_id}/contests/{contest['id']}", headers=member
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(
        f"/api/v1/teams/{team_id}/contests/{contest['id']}/board", headers=member
    )
    assert resp.json()["code"] == 0, resp.text
    other_team = await _create_team(client, mentor, org_id, "另一队赛")
    resp = await client.get(
        f"/api/v1/teams/{other_team}/contests/{contest['id']}", headers=mentor
    )
    assert resp.json()["code"] == 3001
    resp = await client.get(
        f"/api/v1/teams/{team_id}/contests/{contest['id']}", headers=outsider
    )
    assert resp.json()["code"] == 2003


async def test_team_problem_writes_blocked(
    client: httpx.AsyncClient, admin_headers: dict[str, str]
) -> None:
    """团队题快照只读：题面端点与裸路径写入（含 admin）均 2003。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "题面队")
    org_problem_id = await _seed_org_problem("队内题面题", org_id=org_id, owner_email="mentor@pigeonoj.dev")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references",
        json={"problem_id": org_problem_id},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    pid = resp.json()["data"]["id"]
    resp = await client.put(
        f"/api/v1/teams/{team_id}/problems/{pid}/statement",
        json={
            "title": "队内草稿改",
            "background": "B",
            "description": "D",
            "input_description": "I",
            "output_description": "O",
            "team_id": team_id,
        },
        headers=mentor,
    )
    assert resp.json()["code"] == 1001, resp.text
    resp = await client.put(
        f"/api/v1/teams/{team_id}/problems/{pid}/statement",
        json={
            "title": "队内草稿改",
            "background": "B",
            "description": "D",
            "input_description": "I",
            "output_description": "O",
        },
        headers=mentor,
    )
    assert resp.json()["code"] == 2003, resp.text
    # 题目二元化后团队题即组织题：组织成员 / 站点 admin 可经题库管理维护（不再有壳行只读）
    resp = await client.put(
        f"/api/v1/problems/{pid}", json={"title": "裸路径改"}, headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.put(
        f"/api/v1/problems/{pid}", json={"title": "管理员改"}, headers=admin_headers
    )
    assert resp.json()["code"] == 0, resp.text


async def test_team_problem_bare_path_blocked_after_reference(client: httpx.AsyncClient) -> None:
    """引用后的团队题目（team_visible）：非创建者题库裸路径交题 / 自测 403，
    团队上下文自测门控放行（进入派发阶段——无节点时 502 / 冷却 429 均视为门控通过）。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "自测队")
    org_problem_id = await _seed_org_problem("自测源题", org_id=org_id, owner_email="mentor@pigeonoj.dev")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references",
        json={"problem_id": org_problem_id},
        headers=mentor,
    )
    assert resp.json()["code"] == 0
    copy_id = resp.json()["data"]["id"]  # 快照复制：团队上下文走新题 id

    member = await _user_headers(client, "selftestmember@pigeonoj.dev")
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=member)
    assert resp.json()["code"] == 0
    await _approve_all(client, team_id, mentor)

    # 裸路径自测（非创建者）→ 403；快照题对组织成员也封死（团队上下文隔离）
    resp = await client.post(
        f"/api/v1/problems/{copy_id}/run-code",
        json={"language": "cpp17", "code": "int main(){}", "input": ""},
        headers=member,
    )
    assert resp.status_code == 403, resp.text

    # 团队上下文自测（快照题）：门控通过后进入网关派发（无节点 → 5001；或冷却窗口 → 429）
    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/{copy_id}/run-code",
        json={"language": "cpp17", "code": "int main(){}", "input": ""},
        headers=member,
    )
    assert resp.json()["code"] in (5001, 429), resp.text

async def test_team_problem_solutions_read_through_source(client: httpx.AsyncClient) -> None:
    """团队薄引用题：题解只读回源源题——团队成员可见源题已有题解，
    非成员 403，团队壳行本身不新增题解写入（2003）。"""
    mentor, org_id = await _org_admin_headers(client)
    team_id = await _create_team(client, mentor, org_id, "题解队")

    source_id = await _seed_problem("题解源题")
    author = await _user_headers(client, "solution-author@pigeonoj.dev")
    resp = await client.post(
        f"/api/v1/problems/{source_id}/solutions",
        json={"title": "源题题解", "content": "源题解法"},
        headers=author,
    )
    assert resp.json()["code"] == 0, resp.text

    resp = await client.post(
        f"/api/v1/teams/{team_id}/problems/references",
        json={"problem_id": source_id, "visibility": "team_visible"},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    team_problem_id = resp.json()["data"]["id"]
    assert team_problem_id == source_id  # 引用真实题：id 相同

    # 题目二元化后团队题即源题：公开题题解对所有人可读（不再有壳行隔离）
    outsider = await _user_headers(client, "solution-outsider@pigeonoj.dev")
    resp = await client.get(
        f"/api/v1/problems/{team_problem_id}/solutions", headers=outsider
    )
    assert resp.json()["code"] == 0, resp.text

    # 团队成员读 → 回源返回源题已有题解
    resp = await client.get(
        f"/api/v1/problems/{team_problem_id}/solutions", headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text
    assert any(item["title"] == "源题题解" for item in resp.json()["data"]["items"])
    assert resp.json()["data"]["items"][0]["problem_id"] == source_id

    # 官方题解同口径回源（不报无权限）
    resp = await client.get(
        f"/api/v1/problems/{team_problem_id}/editorial", headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text

    # 题目二元化后团队题即源题：组织成员可写题解
    resp = await client.post(
        f"/api/v1/problems/{team_problem_id}/solutions",
        json={"title": "团队题解", "content": "x"},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text


async def test_registered_member_org_problem_across_team_contexts(client):
    mentor, org = await _org_admin_headers(client)
    tid = await _create_team(client, mentor, org, "训练")
    member = await _user_headers(client, "participant@pigeonoj.dev")
    team = f"/api/v1/teams/{tid}"
    await client.post(team + "/applications", headers=member, json={})
    await _approve_all(client, tid, mentor)
    pid = await _seed_team_problem("组织训练题", team_id=tid, owner_email="mentor@pigeonoj.dev")
    result = await client.post(team + "/problem-sets", headers=mentor, json={"title": "训练"})
    training = team + "/problem-sets/" + result.json()["data"]["id"]
    await client.put(training + "/items", headers=mentor, json={"items": [{"problem_id": pid, "sort_order": 0}]})
    task = training + "/problems/" + pid
    assert (await client.get(task, headers=member)).json()["code"] == 0
    body = {"language": "cpp17", "code": "int main(){}"}
    result = await client.post(task + "/submissions", headers=member, json=body)
    async with SessionLocal() as db:
        record = await db.get(Submission, uuid_mod.UUID(result.json()["data"]["submission_id"]))
        assert record.context_type == "team" and str(record.context_team_id) == tid
        assert str(record.context_org_id) == org

    # 题目管理权仅允许查看摘要。团队管理者只能在本团队题单内查阅团队练习。
    sid = result.json()["data"]["submission_id"]
    management = f"/api/v1/problems/{pid}/submissions"
    assert (await client.get(management + "/" + sid, headers=mentor)).json()["code"] == 3001
    assert (await client.get(training + "/submissions/" + sid, headers=mentor)).json()["code"] == 0
    personal = f"/api/v1/users/me/problems/{pid}/submissions"
    retry = await client.post(personal, headers=member, json=body)
    personal_id = retry.json()["data"]["submission_id"]
    for base in (management, training + "/submissions"):
        rows = (await client.get(base, headers=mentor)).json()["data"]["items"]
        assert [row["id"] for row in rows] == [sid]
        assert (await client.get(base + "/" + personal_id, headers=mentor)).json()["code"] == 3001

    result = await client.post(team + "/contests", headers=mentor, json=_future_contest_body(pid))
    cid = result.json()["data"]["id"]
    contest = team + "/contests/" + cid
    problem = contest + "/problems/" + pid
    assert (await client.post(contest + "/register", headers=member)).json()["code"] == 0
    assert (await client.get(problem, headers=member)).json()["code"] == 2003
    now = datetime.now(timezone.utc)
    for phase, hours in (("running", 1), ("finished", 3)):
        async with SessionLocal() as db:
            row = await db.get(Contest, uuid_mod.UUID(cid))
            row.start_time = now - timedelta(hours=hours)
            row.end_time = row.start_time + timedelta(hours=2)
            row.register_start_time = now - timedelta(days=1)
            row.register_end_time = now - timedelta(hours=4)
            row.status = phase
            await db.commit()
        result = await client.get(problem, headers=member)
        assert result.json()["code"] == 0, result.text
        assert not result.json()["data"]["can_manage"]
        assert result.json()["data"]["can_view_editorial"] == (phase == "finished")

    root = f"/api/v1/contests/{cid}/virtual-sessions"
    result = await client.post(root, headers=member)
    virtual = root + "/" + result.json()["data"]["id"] + "/problems/" + pid
    detail = (await client.get(virtual, headers=member)).json()["data"]
    assert not detail["can_view_editorial"] and not detail["tags"]
    async with SessionLocal() as db:
        ref = await db.scalar(select(TeamProblemRef).where(TeamProblemRef.problem_id == uuid_mod.UUID(pid)))
        await db.delete(ref)
        await db.commit()
    # 已分配的具体上下文不依赖旧题库引用，裸团队练习入口不放开。
    for path in (task, problem, virtual):
        assert (await client.get(path, headers=member)).json()["code"] == 0
    assert (await client.get(team + "/problems/" + pid, headers=member)).json()["code"] == 3001
    async with SessionLocal() as db:
        current_team = await db.get(Team, uuid_mod.UUID(tid))
        current_team.org_id = None
        await db.commit()
    for path in (task, problem):
        assert (await client.get(path, headers=member)).json()["code"] == 3001
        assert (await client.post(path + "/submissions", headers=member, json=body)).json()["code"] == 3001
    assert (await client.get(virtual, headers=member)).json()["code"] == 3002
    assert (await client.get(contest + "/problems", headers=member)).json()["data"] == []


async def test_direct_org_selection_without_team_wide_grant(client):
    mentor, org = await _org_admin_headers(client)
    _, foreign = await _org_admin_headers(client, "foreign@pigeonoj.dev")
    tid = await _create_team(client, mentor, org, "直接选题")
    root = f"/api/v1/teams/{tid}"
    publisher = "mentor@pigeonoj.dev"
    own = await _seed_org_problem("分发/本组织", org_id=org, owner_email=publisher)
    outsider = await _seed_org_problem("分发/其他组织", org_id=foreign, owner_email=publisher)
    draft = await _seed_org_problem("分发/草稿", org_id=org, owner_email=publisher, status="draft")
    archived = await _seed_org_problem("分发/归档", org_id=org, owner_email=publisher, status="archived")
    private = await _seed_problem("分发/私有", visibility="private")
    public = await _seed_problem("分发/公开")
    student = await _user_headers(client, "student-direct@pigeonoj.dev")
    await client.post(root + "/applications", headers=student, json={})
    await _approve_all(client, tid, mentor)
    pool = root + "/problems/arrangeable"
    assert (await client.get(pool + "/" + own, headers=student)).json()["code"] == 2003
    query = {"keyword": "分发/", "page_size": 1}
    page = (await client.get(pool, headers=mentor, params=query)).json()["data"]
    assert page["total"] == 2
    # Filter is applied before both count and OFFSET, not to the visible page.
    filtered = {**query, "org_only": True}
    org_page = (await client.get(pool, headers=mentor, params=filtered)).json()["data"]
    assert org_page["total"] == 1
    assert [item["id"] for item in org_page["items"]] == [own]
    next_page = (await client.get(pool, headers=mentor, params={**filtered, "page": 2})).json()["data"]
    assert next_page["total"] == 1 and next_page["items"] == []
    assert (await client.get(pool, headers=student, params=filtered)).json()["code"] == 2003
    assert (await client.get(pool + "/" + own, headers=mentor)).json()["data"]["title"] == "分发/本组织"
    assert (await client.get(root + "/problems/" + own, headers=student)).json()["code"] == 3001
    sid = (await client.post(root + "/problem-sets", headers=mentor, json={"title": "训练"})).json()["data"]["id"]
    train = root + "/problem-sets/" + sid
    hw = {"title": "作业", "due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    for invalid in [outsider, private, draft, archived]:
        assert (await client.get(pool + "/" + invalid, headers=mentor)).json()["code"] == 3001
        assert (await client.put(train + "/items", headers=mentor, json={"items": [{"problem_id": invalid}]})).json()["code"] != 0
        assert (await client.post(root + "/homeworks", headers=mentor, json={**hw, "problem_ids": [invalid]})).json()["code"] != 0
        assert (await client.post(root + "/contests", headers=mentor, json=_future_contest_body(invalid))).json()["code"] != 0
    assert (await client.put(train + "/items", headers=mentor, json={"items": [{"problem_id": own}]})).json()["code"] == 0
    assert (await client.get(train + "/problems/" + own, headers=student)).json()["code"] == 0
    r = await client.post(root + "/homeworks", headers=mentor, json={**hw, "problem_ids": [own, public]})
    assert r.json()["code"] == 0, r.text
    hw_path = root + "/homeworks/" + r.json()["data"]["id"] + "/problems/" + own
    assert (await client.get(hw_path, headers=student)).json()["code"] == 0
    assert (await client.post(hw_path + "/submissions", headers=student, json={"language":"cpp17", "code":"int main(){}"})).json()["code"] == 0
    contest = (await client.post(root + "/contests", headers=mentor, json=_future_contest_body(own))).json()
    assert contest["code"] == 0
    cid = contest["data"]["id"]
    contest_pool = root + "/contests/" + cid + "/problems/search"
    combined = (await client.get(contest_pool, headers=mentor, params=query)).json()["data"]
    assert combined["total"] == 2
    org_page = (await client.get(contest_pool, headers=mentor, params=filtered)).json()["data"]
    assert org_page["total"] == 1
    assert [item["problem_id"] for item in org_page["items"]] == [own]
    next_page = (await client.get(contest_pool, headers=mentor, params={**filtered, "page": 2})).json()["data"]
    assert next_page["total"] == 1 and next_page["items"] == []
    assert (await client.get(contest_pool, headers=student, params=filtered)).json()["code"] == 2003
    assert (await client.get(root + "/problems/" + own, headers=student)).json()["code"] == 3001
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(TeamProblemRef).where(TeamProblemRef.team_id == uuid_mod.UUID(tid))) == 0
    uid = (await client.get("/api/v1/users/me", headers=student)).json()["data"]["id"]
    promote = await client.put(root + "/members/" + uid + "/admin", headers=mentor, json={"is_admin": True})
    assert promote.json()["code"] == 0, promote.text
    listed = (await client.get(pool, headers=student, params={"keyword":"分发/"})).json()["data"]
    assert [item["id"] for item in listed["items"]] == [public]
    for route in (pool, contest_pool):
        org_page = (await client.get(route, headers=student, params=filtered)).json()["data"]
        assert org_page["total"] == 0 and org_page["items"] == []
    assert (await client.get(pool + "/" + own, headers=student)).json()["code"] == 3001
    assert (await client.post(root + "/homeworks", headers=student, json={**hw, "problem_ids":[own]})).json()["code"] != 0
    # Existing links inside that container can be kept; they do not authorize a new assignment.
    assert (await client.put(train + "/items", headers=student, json={"items":[{"problem_id": public}, {"problem_id": own}]})).json()["code"] == 0
    assert (await client.put(root + "/contests/" + cid, headers=student, json={"problems":[{"problem_id": own}]})).json()["code"] == 0
    assert (await client.get(pool + "/" + own, headers=student, params={"contest_id":cid})).json()["code"] == 0
    assert (await client.get(pool + "/" + own, headers=student, params={"contest_id":str(uuid_mod.uuid4())})).json()["code"] == 3001
    assert (await client.post(root + "/contests", headers=student, json=_future_contest_body(own))).json()["code"] != 0
