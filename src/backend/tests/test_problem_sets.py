"""题单模块集成测试（docs/contracts.md §8）。

覆盖：创建权限、题单中心可见性、详情访问控制、题目编排校验与排序、下线语义。
"""
from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime

import httpx
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.judge import Submission
from app.models.problem import Problem
from app.models.user import User

from .conftest import api_login


async def _seed_problem(
    title: str, *, status: str = "published", visibility: str = "public",
    owner_email: str = "admin@pigeonoj.dev",
) -> str:
    """种子题目：published 需带 verified_at（CHECK 约束）。"""
    async with SessionLocal() as db:
        uid = (
            await db.execute(select(User).where(User.email == owner_email))
        ).scalar_one().id
        problem = Problem(
            title=title,
            description="D",
            owner_id=uid,
            status=status,
            visibility=visibility,
            verified_at=datetime.now() if status == "published" else None,
        )
        db.add(problem)
        await db.commit()
        return str(problem.id)


async def _manager_headers(client: httpx.AsyncClient) -> dict[str, str]:
    """全站题单管理角色请求头（tutor 已下线，公开题单创建 / 管理收敛为 admin）。"""
    token = await api_login(client, "admin@pigeonoj.dev", "Admin@123")
    return {"Authorization": f"Bearer {token}"}


async def test_create_requires_manager_role(client: httpx.AsyncClient, user_headers) -> None:
    """普通用户创建题单 → 2003；admin 创建 → 0（tutor 已下线）。"""
    resp = await client.post(
        "/api/v1/problem-sets", json={"title": "我的题单"}, headers=user_headers
    )
    assert resp.json()["code"] == 2003, resp.text

    manager = await _manager_headers(client)
    resp = await client.post(
        "/api/v1/problem-sets",
        json={"title": "入门 100 题", "description": "新手向", "visibility": "public"},
        headers=manager,
    )
    body = resp.json()
    assert body["code"] == 0, resp.text
    assert body["data"]["visibility"] == "public"
    assert body["data"]["item_count"] == 0

    # 团队分支可见性随 teams 模块开放 → 1001（team_visible / admin_visible 均拒绝）
    for visibility in ("team_visible", "admin_visible"):
        resp = await client.post(
            "/api/v1/problem-sets",
            json={"title": "团队题单", "visibility": visibility},
            headers=manager,
        )
        assert resp.json()["code"] == 1001


async def test_center_lists_public_active_only(client: httpx.AsyncClient) -> None:
    """题单中心：仅公开且未下线；私有题单不出现；下线后消失。"""
    manager = await _manager_headers(client)
    pub = (
        await client.post(
            "/api/v1/problem-sets", json={"title": "公开题单A"}, headers=manager
        )
    ).json()["data"]["id"]
    await client.post(
        "/api/v1/problem-sets", json={"title": "私有题单B", "visibility": "private"}, headers=manager
    )

    resp = await client.get("/api/v1/problem-sets")
    items = resp.json()["data"]["items"]
    assert [it["id"] for it in items] == [pub]

    # 下线公开题单 → 中心不再展示
    resp = await client.post(f"/api/v1/problem-sets/{pub}/archive", headers=manager)
    assert resp.json()["code"] == 0
    resp = await client.get("/api/v1/problem-sets")
    assert resp.json()["data"]["items"] == []


async def test_detail_visibility(client: httpx.AsyncClient, user_headers) -> None:
    """公开题单匿名可看；私有题单仅创建者 / 管理角色可见（2003）。"""
    manager = await _manager_headers(client)
    pub = (
        await client.post("/api/v1/problem-sets", json={"title": "公开C"}, headers=manager)
    ).json()["data"]["id"]
    priv = (
        await client.post(
            "/api/v1/problem-sets", json={"title": "私有D", "visibility": "private"}, headers=manager
        )
    ).json()["data"]["id"]

    resp = await client.get(f"/api/v1/problem-sets/{pub}")
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["can_manage"] is False

    # 匿名 / 普通用户访问私有题单 → 2003
    resp = await client.get(f"/api/v1/problem-sets/{priv}")
    assert resp.json()["code"] == 2003
    resp = await client.get(f"/api/v1/problem-sets/{priv}", headers=user_headers)
    assert resp.json()["code"] == 2003

    # 创建者可见
    resp = await client.get(f"/api/v1/problem-sets/{priv}", headers=manager)
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["can_manage"] is True

    # 不存在的题单 → 3001
    resp = await client.get(f"/api/v1/problem-sets/{uuid_mod.uuid4()}")
    assert resp.json()["code"] == 3001


async def test_detail_items_limits_and_solve_status(
    client: httpx.AsyncClient, user_headers
) -> None:
    """题单详情条目带题目限制与登录用户作答状态（三态）；匿名 solved 恒 null。"""
    manager = await _manager_headers(client)
    sid = (
        await client.post("/api/v1/problem-sets", json={"title": "限制与状态"}, headers=manager)
    ).json()["data"]["id"]
    p1 = await _seed_problem("状态一")
    p2 = await _seed_problem("状态二")
    p3 = await _seed_problem("状态三")
    await client.put(
        f"/api/v1/problem-sets/{sid}/items",
        json={"items": [{"problem_id": p1}, {"problem_id": p2}, {"problem_id": p3}]},
        headers=manager,
    )

    # 用户 p1 AC、p2 仅 WA、p3 未提交
    async with SessionLocal() as db:
        user = (
            await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))
        ).scalar_one()
        for pid, status in ((p1, "accepted"), (p2, "wrong_answer")):
            db.add(
                Submission(
                    user_id=user.id,
                    problem_id=uuid_mod.UUID(pid),
                    language="cpp17",
                    code="c",
                    status=status,
                )
            )
        await db.commit()

    resp = await client.get(f"/api/v1/problem-sets/{sid}", headers=user_headers)
    items = {i["problem_id"]: i for i in resp.json()["data"]["items"]}
    assert items[p1]["solved"] is True
    assert items[p2]["solved"] is False
    assert items[p3]["solved"] is None
    assert items[p1]["time_limit_ms"] > 0
    assert items[p1]["memory_limit_mb"] > 0
    assert all(item["submission_count"] is None and item["accepted_count"] is None for item in items.values())

    # 匿名：solved 恒 null
    resp = await client.get(f"/api/v1/problem-sets/{sid}")
    assert all(i["solved"] is None for i in resp.json()["data"]["items"])
    assert all(i["submission_count"] is None and i["accepted_count"] is None for i in resp.json()["data"]["items"])


async def test_detail_items_pagination(
    client: httpx.AsyncClient, user_headers
) -> None:
    """题单详情题目分页：items 仅当前页；items_total / item_ids 全量；进度按全量统计。"""
    manager = await _manager_headers(client)
    sid = (
        await client.post("/api/v1/problem-sets", json={"title": "分页题单"}, headers=manager)
    ).json()["data"]["id"]
    pids = [await _seed_problem(f"分页题 {i}") for i in range(3)]
    await client.put(
        f"/api/v1/problem-sets/{sid}/items",
        json={"items": [{"problem_id": pid, "sort_order": i} for i, pid in enumerate(pids)]},
        headers=manager,
    )

    resp = await client.get(
        f"/api/v1/problem-sets/{sid}?page=1&page_size=2", headers=user_headers
    )
    data = resp.json()["data"]
    assert [i["problem_id"] for i in data["items"]] == pids[:2]
    assert data["items_total"] == 3
    assert data["item_ids"] == pids
    assert data["page"] == 1 and data["page_size"] == 2

    # 第 2 页只剩 1 题；已解统计仍按全量（先给 p1 造 AC）
    async with SessionLocal() as db:
        user = (
            await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))
        ).scalar_one()
        db.add(
            Submission(
                user_id=user.id,
                problem_id=uuid_mod.UUID(pids[0]),
                language="cpp17",
                code="c",
                status="accepted",
            )
        )
        await db.commit()

    resp = await client.get(
        f"/api/v1/problem-sets/{sid}?page=2&page_size=2", headers=user_headers
    )
    data = resp.json()["data"]
    assert [i["problem_id"] for i in data["items"]] == pids[2:]
    assert data["items_total"] == 3
    assert data["solved_count"] == 1


async def test_items_incremental_arrange(client: httpx.AsyncClient) -> None:
    """增量编排：添加 / 重复 409 / 移动重排 / 删除。"""
    manager = await _manager_headers(client)
    sid = (
        await client.post("/api/v1/problem-sets", json={"title": "增量编排"}, headers=manager)
    ).json()["data"]["id"]
    p1, p2, p3 = [await _seed_problem(f"增量题 {i}") for i in range(3)]

    for pid in (p1, p2, p3):
        resp = await client.post(
            f"/api/v1/problem-sets/{sid}/items",
            json={"problem_id": pid},
            headers=manager,
        )
        assert resp.json()["code"] == 0, resp.text

    # 重复添加 → 3003
    resp = await client.post(
        f"/api/v1/problem-sets/{sid}/items", json={"problem_id": p1}, headers=manager
    )
    assert resp.json()["code"] == 3003

    # 移动 p3 到首位 → [p3, p1, p2]，sort_order 重排 0..2
    resp = await client.put(
        f"/api/v1/problem-sets/{sid}/items/{p3}/position",
        json={"position": 0},
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text
    data = (
        await client.get(f"/api/v1/problem-sets/{sid}?page_size=100")
    ).json()["data"]
    assert [i["problem_id"] for i in data["items"]] == [p3, p1, p2]
    assert [i["sort_order"] for i in data["items"]] == [0, 1, 2]

    # 删除 p1；再删同题 → 3001
    resp = await client.delete(
        f"/api/v1/problem-sets/{sid}/items/{p1}", headers=manager
    )
    assert resp.json()["code"] == 0
    data = (
        await client.get(f"/api/v1/problem-sets/{sid}?page_size=100")
    ).json()["data"]
    assert [i["problem_id"] for i in data["items"]] == [p3, p2]
    resp = await client.delete(
        f"/api/v1/problem-sets/{sid}/items/{p1}", headers=manager
    )
    assert resp.json()["code"] == 3001


async def test_items_page_arrange_batch(client: httpx.AsyncClient) -> None:
    """按页批量编排（统一保存）：删除 + 本页重排 + 末尾追加一次提交。"""
    manager = await _manager_headers(client)
    sid = (
        await client.post(
            "/api/v1/problem-sets", json={"title": "按页编排"}, headers=manager
        )
    ).json()["data"]["id"]
    pids = [await _seed_problem(f"按页题 {i}") for i in range(6)]
    p1, p2, p3, p4, p5, p6 = pids
    await client.put(
        f"/api/v1/problem-sets/{sid}/items",
        json={"items": [{"problem_id": pid, "sort_order": i} for i, pid in enumerate(pids)]},
        headers=manager,
    )
    p7 = await _seed_problem("按页题 6")

    # 第 2 页（p4/p5/p6）：删除 p5、重排为 [p6, p4]、追加 p7
    resp = await client.put(
        f"/api/v1/problem-sets/{sid}/items/batch",
        json={
            "page": 2,
            "page_size": 3,
            "removed_problem_ids": [p5],
            "appended_problem_ids": [p7],
            "ordered_problem_ids": [p6, p4],
        },
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text
    data = (
        await client.get(f"/api/v1/problem-sets/{sid}?page_size=100")
    ).json()["data"]
    assert [i["problem_id"] for i in data["items"]] == [p1, p2, p3, p6, p4, p7]
    assert [i["sort_order"] for i in data["items"]] == list(range(6))

    # 新增题也可参与本页顺序（不仅限于追加末尾）
    p8 = await _seed_problem("按页题 7")
    resp = await client.put(
        f"/api/v1/problem-sets/{sid}/items/batch",
        json={
            "page": 1,
            "page_size": 3,
            "appended_problem_ids": [p8],
            "ordered_problem_ids": [p2, p8, p1],
        },
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text
    data = (
        await client.get(f"/api/v1/problem-sets/{sid}?page_size=100")
    ).json()["data"]
    assert [i["problem_id"] for i in data["items"]] == [p2, p8, p1, p3, p6, p4, p7]

    # 追加已存在题目 → 3003
    resp = await client.put(
        f"/api/v1/problem-sets/{sid}/items/batch",
        json={"page": 1, "page_size": 3, "appended_problem_ids": [p1]},
        headers=manager,
    )
    assert resp.json()["code"] == 3003

    # 移除不在题单中的题目 → 3001
    resp = await client.put(
        f"/api/v1/problem-sets/{sid}/items/batch",
        json={
            "page": 1,
            "page_size": 3,
            "removed_problem_ids": [str(uuid_mod.uuid4())],
        },
        headers=manager,
    )
    assert resp.json()["code"] == 3001

    # 追加未发布题目 → 1001
    draft = await _seed_problem("草稿题", status="draft")
    resp = await client.put(
        f"/api/v1/problem-sets/{sid}/items/batch",
        json={"page": 1, "page_size": 3, "appended_problem_ids": [draft]},
        headers=manager,
    )
    assert resp.json()["code"] == 1001


async def test_center_mine_shows_own_private(client: httpx.AsyncClient) -> None:
    """题单中心 mine=true：仅本人未下线题单（含私有）；匿名 401；默认列表仍仅公开。"""
    manager = await _manager_headers(client)
    priv = (
        await client.post(
            "/api/v1/problem-sets",
            json={"title": "我的私有题单", "visibility": "private"},
            headers=manager,
        )
    ).json()["data"]["id"]

    # 创建者：mine=true 可见私有题单
    resp = await client.get("/api/v1/problem-sets?mine=true", headers=manager)
    assert [i["id"] for i in resp.json()["data"]["items"]] == [priv]

    # 默认中心列表：私有题单不出现
    resp = await client.get("/api/v1/problem-sets", headers=manager)
    assert resp.json()["data"]["items"] == []

    # 匿名：mine=true → 401
    resp = await client.get("/api/v1/problem-sets?mine=true")
    assert resp.status_code == 401


async def test_private_problem_context_access_control(
    client: httpx.AsyncClient, user_headers, admin_headers
) -> None:
    """私有已发布题访问矩阵：创建者经题单上下文可看可交；他人题单内可看可交
    （创建者编入即视为经题单分发）；题库裸路径一律 403（直访 / 直提 / 提交列表 / 自测）。"""
    manager = await _manager_headers(client)
    pid = await _seed_problem(
        "上下文私有题", visibility="private", owner_email="admin@pigeonoj.dev"
    )

    sid = (
        await client.post("/api/v1/problem-sets", json={"title": "上下文公开题单"}, headers=manager)
    ).json()["data"]["id"]
    resp = await client.put(
        f"/api/v1/problem-sets/{sid}/items", json={"items": [{"problem_id": pid}]}, headers=manager
    )
    assert resp.json()["code"] == 0, resp.text  # 创建者可把自己的私有题编入题单

    # ---- 创建者（admin）：题库裸路径放行 ----
    assert (await client.get(f"/api/v1/problems/{pid}", headers=manager)).json()["code"] == 0
    r = await client.post(
        "/api/v1/submissions",
        json={"problem_id": pid, "language": "cpp17", "code": "int main(){}"},
        headers=manager,
    )
    assert r.json()["code"] == 0

    # ---- 他人（user）：题单上下文放行 ----
    assert (
        await client.get(f"/api/v1/problem-sets/{sid}/problems/{pid}", headers=user_headers)
    ).json()["code"] == 0
    r = await client.post(
        f"/api/v1/problem-sets/{sid}/problems/{pid}/submissions",
        json={"language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )
    assert r.json()["code"] == 0, r.text

    # ---- 他人（user）：题库裸路径一律 403 ----
    r = await client.get(f"/api/v1/problems/{pid}", headers=user_headers)
    assert r.status_code == 403, r.text
    r = await client.post(
        "/api/v1/submissions",
        json={"problem_id": pid, "language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )
    assert r.status_code == 403, r.text
    r = await client.get(f"/api/v1/problems/{pid}/submissions", headers=user_headers)
    assert r.json()["code"] == 2003
    r = await client.post(
        f"/api/v1/problems/{pid}/run-code",
        json={"language": "cpp17", "code": "int main(){}", "input": ""},
        headers=user_headers,
    )
    assert r.status_code == 403, r.text

    # 未发布（草稿）不可加入题单（任何角色）
    draft = await _seed_problem("草稿题2", status="draft")
    resp = await client.put(
        f"/api/v1/problem-sets/{sid}/items",
        json={"items": [{"problem_id": pid}, {"problem_id": draft}]},
        headers=manager,
    )
    assert resp.json()["code"] == 1001


async def test_replace_items_validation_and_ordering(client: httpx.AsyncClient) -> None:
    """编排题目：已发布公开题方可加入；同题单内重复 → 3003；按 sort_order 展示。"""
    manager = await _manager_headers(client)
    sid = (
        await client.post("/api/v1/problem-sets", json={"title": "编排题单"}, headers=manager)
    ).json()["data"]["id"]
    p1 = await _seed_problem("题目一")
    p2 = await _seed_problem("题目二")
    draft = await _seed_problem("草稿题", status="draft")
    private = await _seed_problem("私有题", visibility="private")

    url = f"/api/v1/problem-sets/{sid}/items"
    # 草稿不可加入 → 1001；admin 本人私有题可加入（admin 同权，docs/contracts.md §8）
    resp = await client.put(url, json={"items": [{"problem_id": draft}]}, headers=manager)
    assert resp.json()["code"] == 1001
    resp = await client.put(url, json={"items": [{"problem_id": private}]}, headers=manager)
    assert resp.json()["code"] == 0, resp.text
    # 同题单内重复 → 3003
    resp = await client.put(
        url, json={"items": [{"problem_id": p1}, {"problem_id": p1, "sort_order": 1}]}, headers=manager
    )
    assert resp.json()["code"] == 3003

    # 正常编排：sort_order 决定展示顺序
    resp = await client.put(
        url,
        json={"items": [{"problem_id": p2, "sort_order": 1}, {"problem_id": p1, "sort_order": 0}]},
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text

    detail = (await client.get(f"/api/v1/problem-sets/{sid}")).json()["data"]
    assert [it["problem_id"] for it in detail["items"]] == [p1, p2]
    assert detail["item_count"] == 2

    # 全量替换：再次提交仅含 p2 → p1 被移除
    resp = await client.put(url, json={"items": [{"problem_id": p2, "sort_order": 0}]}, headers=manager)
    assert resp.json()["code"] == 0
    detail = (await client.get(f"/api/v1/problem-sets/{sid}")).json()["data"]
    assert [it["problem_id"] for it in detail["items"]] == [p2]


async def test_archived_set_access_control(client: httpx.AsyncClient, user_headers) -> None:
    """下线题单：中心不可见；创建者 / 管理角色可直接查看；普通用户 → 2003。"""
    manager = await _manager_headers(client)
    sid = (
        await client.post("/api/v1/problem-sets", json={"title": "下线题单"}, headers=manager)
    ).json()["data"]["id"]
    await client.post(f"/api/v1/problem-sets/{sid}/archive", headers=manager)

    resp = await client.get(f"/api/v1/problem-sets/{sid}", headers=user_headers)
    assert resp.json()["code"] == 2003
    resp = await client.get(f"/api/v1/problem-sets/{sid}", headers=manager)
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["status"] == "archived"

    # 非管理角色不可编辑 / 下线他人题单 → 2003
    resp = await client.post(f"/api/v1/problem-sets/{sid}/archive", headers=user_headers)
    assert resp.json()["code"] == 2003


async def test_update_set_meta(client: httpx.AsyncClient) -> None:
    """编辑题单元信息：title / visibility 缺省不动，传即改。"""
    manager = await _manager_headers(client)
    sid = (
        await client.post("/api/v1/problem-sets", json={"title": "原标题"}, headers=manager)
    ).json()["data"]["id"]
    resp = await client.put(
        f"/api/v1/problem-sets/{sid}",
        json={"title": "新标题", "visibility": "private"},
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text
    detail = (await client.get(f"/api/v1/problem-sets/{sid}", headers=manager)).json()["data"]
    assert detail["title"] == "新标题"
    assert detail["visibility"] == "private"


async def test_admin_manage_list(client: httpx.AsyncClient, user_headers) -> None:
    """/admin/problem-sets 管理视图：admin 全量（含私有、已下线）；普通用户 2003；
    来源过滤 solo / team（tutor 已下线，全站题单管理角色 = admin 单一身份）。"""
    manager = await _manager_headers(client)
    pub = (
        await client.post("/api/v1/problem-sets", json={"title": "管理公开"}, headers=manager)
    ).json()["data"]["id"]
    await client.post(
        "/api/v1/problem-sets", json={"title": "管理私有", "visibility": "private"}, headers=manager
    )
    await client.post(f"/api/v1/problem-sets/{pub}/archive", headers=manager)

    # 普通用户 → 2003
    resp = await client.get("/api/v1/admin/problem-sets", headers=user_headers)
    assert resp.json()["code"] == 2003

    # admin：全量（含私有 + 已下线）
    resp = await client.get("/api/v1/admin/problem-sets", headers=manager)
    assert resp.json()["code"] == 0, resp.text
    titles = {it["title"] for it in resp.json()["data"]["items"]}
    assert {"管理公开", "管理私有"} <= titles

    # 状态过滤：archived 仅含已下线
    resp = await client.get(
        "/api/v1/admin/problem-sets?status=archived", headers=manager
    )
    items = resp.json()["data"]["items"]
    assert items and all(it["status"] == "archived" for it in items)

    # 管理视图总数（admin 创建的 2 个全站题单）
    resp = await client.get("/api/v1/admin/problem-sets", headers=manager)
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["total"] == 2

    # 来源过滤：solo=全站题单（2 个均 solo，列表项带 team_id=null）/ team=团队题单
    resp = await client.get(
        "/api/v1/admin/problem-sets?ownership=solo", headers=manager
    )
    assert resp.json()["code"] == 0
    items = resp.json()["data"]["items"]
    assert resp.json()["data"]["total"] == 2
    assert all(it["team_id"] is None for it in items)

    # 团队题单（team_id 非空）出现在管理视图且可按 ownership=team 过滤
    from sqlalchemy import select as sa_select

    from app.core.database import SessionLocal
    from app.models.problem_set import ProblemSet as ProblemSetModel
    from app.models.team import Team as TeamModel
    from app.models.user import User as UserModel

    async with SessionLocal() as db:
        admin_uid = (
            await db.execute(sa_select(UserModel).where(UserModel.email == "admin@pigeonoj.dev"))
        ).scalar_one().id
        team = TeamModel(name="管理来源队", creator_id=admin_uid)
        db.add(team)
        await db.flush()
        db.add(
            ProblemSetModel(
                title="管理团队题单",
                owner_id=admin_uid,
                team_id=team.id,
                visibility="team_visible",
                status="active",
            )
        )
        await db.commit()
    resp = await client.get(
        "/api/v1/admin/problem-sets?ownership=team", headers=manager
    )
    assert resp.json()["code"] == 0, resp.text
    items = resp.json()["data"]["items"]
    assert resp.json()["data"]["total"] == 1
    assert items[0]["title"] == "管理团队题单"
    assert items[0]["team_id"] is not None
    assert items[0]["visibility"] == "team_visible"

    # 非法 ownership → 1001
    resp = await client.get(
        "/api/v1/admin/problem-sets?ownership=bogus", headers=manager
    )
    assert resp.json()["code"] == 1001


async def test_set_submission(client: httpx.AsyncClient, user_headers) -> None:
    """题单内交题：题单可见 + 题目属于该题单才可提交；落库走统一判题链路。"""
    manager = await _manager_headers(client)
    sid = (
        await client.post("/api/v1/problem-sets", json={"title": "交题题单"}, headers=manager)
    ).json()["data"]["id"]
    p1 = await _seed_problem("题单内题目")
    p_outside = await _seed_problem("题单外题目")
    await client.put(
        f"/api/v1/problem-sets/{sid}/items",
        json={"items": [{"problem_id": p1, "sort_order": 0}]},
        headers=manager,
    )

    url = f"/api/v1/problem-sets/{sid}/problems/{p1}/submissions"
    body = {"language": "cpp17", "code": "int main(){}"}

    # 正常提交 → 0，submission_id 返回，落库为 practice 提交
    resp = await client.post(url, json=body, headers=user_headers)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["submission_id"]

    # 题目不属于该题单 → 3001
    resp = await client.post(
        f"/api/v1/problem-sets/{sid}/problems/{p_outside}/submissions",
        json=body, headers=user_headers,
    )
    assert resp.json()["code"] == 3001

    # 私有题单非创建者 → 2003（不泄漏存在性语义按可见性拦截）
    priv = (
        await client.post(
            "/api/v1/problem-sets", json={"title": "私有交题", "visibility": "private"},
            headers=manager,
        )
    ).json()["data"]["id"]
    await client.put(
        f"/api/v1/problem-sets/{priv}/items",
        json={"items": [{"problem_id": p1, "sort_order": 0}]},
        headers=manager,
    )
    resp = await client.post(
        f"/api/v1/problem-sets/{priv}/problems/{p1}/submissions",
        json=body, headers=user_headers,
    )
    assert resp.json()["code"] == 2003

    # 代码超 64KB → 1001
    resp = await client.post(
        url, json={"language": "cpp17", "code": "a" * (64 * 1024 + 1)}, headers=user_headers
    )
    assert resp.json()["code"] == 1001


async def test_set_problem_detail(client: httpx.AsyncClient, user_headers) -> None:
    """题单内题目详情（统一入口）：归属校验后返回与题库一致的详情装配。"""
    manager = await _manager_headers(client)
    sid = (
        await client.post("/api/v1/problem-sets", json={"title": "详情题单"}, headers=manager)
    ).json()["data"]["id"]
    p1 = await _seed_problem("题单内详情题目")
    p_outside = await _seed_problem("题单外详情题目")
    await client.put(
        f"/api/v1/problem-sets/{sid}/items",
        json={"items": [{"problem_id": p1, "sort_order": 0}]},
        headers=manager,
    )

    url = f"/api/v1/problem-sets/{sid}/problems/{p1}"

    # 匿名可看公开题单内题目详情，结构与题库详情一致
    resp = await client.get(url)
    body = resp.json()
    assert body["code"] == 0, resp.text
    assert body["data"]["id"] == p1
    assert body["data"]["title"] == "题单内详情题目"
    assert "samples" in body["data"] and "difficulty" in body["data"]
    assert body["data"]["can_manage"] is False

    # 题目不属于该题单 → 3001
    resp = await client.get(f"/api/v1/problem-sets/{sid}/problems/{p_outside}")
    assert resp.json()["code"] == 3001

    # 私有题单 → 2003
    priv = (
        await client.post(
            "/api/v1/problem-sets", json={"title": "私有详情", "visibility": "private"},
            headers=manager,
        )
    ).json()["data"]["id"]
    resp = await client.get(f"/api/v1/problem-sets/{priv}/problems/{p1}")
    assert resp.json()["code"] == 2003
