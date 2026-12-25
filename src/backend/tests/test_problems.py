"""题库模块集成测试：权限、可见性、生命周期、验题流程、提交历史（docs/contracts.md §7）。"""
from __future__ import annotations

import urllib.parse
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select, text

from app.models.judge import Submission, SubmissionTestCaseResult
from app.models.problem import Problem, TestCase

from app.models.user import User
from app.core.database import SessionLocal
from app.core.exceptions import AUTH_FORBIDDEN

from .conftest import api_login, create_org, register_user


@pytest_asyncio.fixture(autouse=True)
async def _auto_fake_storage(fake_storage):
    """题库测试统一使用内存对象存储，避免依赖本地 MinIO。"""
    return fake_storage


async def _create_problem(client, admin_headers, **overrides) -> dict:
    payload = {
        "title": "A+B Problem",
        "background": "经典入门题",
        "description": "计算 A+B",
        "input_description": "一行两个整数 A B",
        "output_description": "一行输出 A+B 的值",
    }
    payload.update(overrides)
    resp = await client.post("/api/v1/problems", json=payload, headers=admin_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["code"] == 0
    return resp.json()["data"]


async def _create_org_problem(client, headers, org_id: str, **overrides) -> dict:
    """组织题库直建（org_member 门），返回题目数据。"""
    payload = {
        "title": "组织题 A+B",
        "background": "组织题背景",
        "description": "计算 A+B",
        "input_description": "一行两个整数 A B",
        "output_description": "一行输出 A+B 的值",
    }
    payload.update(overrides)
    resp = await client.post(f"/api/v1/orgs/{org_id}/problems", json=payload, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]


async def _org_member_headers(client, email: str = "mentor@pigeonoj.dev") -> tuple[dict, str]:
    """注册用户 → 创建组织并任命为组织管理员 → (headers, org_id)。"""
    await register_user(client, email)
    token = await api_login(client, email, "Pass@123")
    headers = {"Authorization": f"Bearer {token}"}
    uid = (await client.get("/api/v1/users/me", headers=headers)).json()["data"]["id"]
    org_id = await create_org(client, f"组织-{email}", [uid])
    return headers, org_id


async def _pass_verification(pid: str) -> None:
    """模拟验题通过：仅打「已验待生效」标记（不晋升；晋升走 apply 端点）。"""
    async with SessionLocal() as db:
        await db.execute(
            text(
                "UPDATE problems SET pending_verified = true, case_status = 'verified', "
                "verified_at = now() WHERE id = :pid"
            ),
            {"pid": pid},
        )
        await db.commit()


async def _apply_pending(client, admin_headers, pid: str) -> None:
    """显式生效暂存集（POST /test-cases/apply）。"""
    resp = await client.post(
        f"/api/v1/problems/{pid}/test-cases/apply", headers=admin_headers
    )
    assert resp.json()["code"] == 0, resp.text


async def _get_cases(client, headers, pid: str) -> list[dict]:
    """GET /problems/{id}/test-cases（独立管理端点）：返回 cases 列表。"""
    resp = await client.get(f"/api/v1/problems/{pid}/test-cases", headers=headers)
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]["cases"]


@pytest.mark.asyncio
async def test_org_member_manage_and_outsider_gate(client, admin_headers):
    """组织题库所有权模型（docs/contracts.md §5）：组织题按组织成员资格判定管理权——

    组织成员可编辑组织内他人创建的题目（owner_id 仅署名）；组织外用户草稿 2003、
    编辑 2003；全站题创建仅 admin（普通用户 2003）。
    """
    mentor, org_id = await _org_member_headers(client)
    # 第二名组织成员
    await register_user(client, "orgpeer@pigeonoj.dev")
    token2 = await api_login(client, "orgpeer@pigeonoj.dev", "Pass@123")
    member2 = {"Authorization": f"Bearer {token2}"}
    uid2 = (await client.get("/api/v1/users/me", headers=member2)).json()["data"]["id"]
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/members", json={"user_ids": [uid2]}, headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text

    await register_user(client, "poutsider@pigeonoj.dev")
    token3 = await api_login(client, "poutsider@pigeonoj.dev", "Pass@123")
    outsider_headers = {"Authorization": f"Bearer {token3}"}

    # mentor 直建组织题（草稿）
    own = await _create_org_problem(client, mentor, org_id, title="导师的题目")

    # 组织外用户：草稿详情 2003、编辑 2003
    resp = await client.get(f"/api/v1/problems/{own['id']}", headers=outsider_headers)
    assert resp.json()["code"] == 2003
    resp = await client.put(
        f"/api/v1/problems/{own['id']}", json={"title": "越权改名"}, headers=outsider_headers
    )
    assert resp.json()["code"] == 2003

    # 第二名组织成员可编辑 mentor 创建的题目（组织题库全员可编辑）
    resp = await client.put(
        f"/api/v1/problems/{own['id']}", json={"title": "同伴改过"}, headers=member2
    )
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["title"] == "同伴改过"

    # 组织题可见性恒 org_visible：显式改为 public 应 1001 且不落库（不再触发 DB CHECK 500）
    resp = await client.put(
        f"/api/v1/problems/{own['id']}", json={"visibility": "public"}, headers=member2
    )
    assert resp.json()["code"] == 1001
    detail = (await client.get(f"/api/v1/problems/{own['id']}", headers=member2)).json()["data"]
    assert detail["visibility"] == "org_visible"

    # scope=mine（组织聚合）：组织成员可见组织题；组织外用户不含
    resp = await client.get("/api/v1/problems?scope=mine", headers=member2)
    titles = {it["title"] for it in resp.json()["data"]["items"]}
    assert "同伴改过" in titles
    resp = await client.get("/api/v1/problems?scope=mine", headers=outsider_headers)
    titles = {it["title"] for it in resp.json()["data"]["items"]}
    assert "同伴改过" not in titles

    # 全站题创建：普通用户 2003（tutor 已下线，公开内容收归 admin）
    resp = await client.post(
        "/api/v1/problems",
        json={
            "title": "T",
            "background": "B",
            "description": "D",
            "input_description": "I",
            "output_description": "O",
        },
        headers=outsider_headers,
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == 2003


@pytest.mark.asyncio
async def test_create_problem_requires_manager_role(client, user_headers):
    resp = await client.post(
        "/api/v1/problems",
        json={
            "title": "T",
            "background": "B",
            "description": "D",
            "input_description": "I",
            "output_description": "O",
        },
        headers=user_headers,
    )
    body = resp.json()
    assert resp.status_code == 403
    assert body["code"] == 2003  # 越权统一 2003（docs/contracts.md §1）


@pytest.mark.asyncio
async def test_create_defaults_and_draft_visibility(client, admin_headers):
    data = await _create_problem(client, admin_headers)
    assert data["status"] == "draft"
    assert data["visibility"] == "public"
    assert data["is_verified"] is False

    # 匿名访问草稿 → 2003；owner 访问 → 可见且带管理标记
    resp = await client.get(f"/api/v1/problems/{data['id']}")
    assert resp.json()["code"] == 2003
    resp = await client.get(f"/api/v1/problems/{data['id']}", headers=admin_headers)
    assert resp.json()["code"] == 0
    detail = resp.json()["data"]
    assert detail["can_manage"] is True
    assert detail["background"] == "经典入门题"
    # 详情不再携带测试点（独立管理端点承担，docs/contracts.md §7）
    assert "test_cases" not in detail
    assert "solution" in detail


@pytest.mark.asyncio
async def test_update_background_roundtrip(client, admin_headers):
    data = await _create_problem(client, admin_headers)

    resp = await client.put(
        f"/api/v1/problems/{data['id']}",
        json={"background": "新的题目背景"},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text

    resp = await client.get(f"/api/v1/problems/{data['id']}", headers=admin_headers)
    assert resp.json()["data"]["background"] == "新的题目背景"


@pytest.mark.asyncio
async def test_validation_failures_use_unified_envelope(client, admin_headers):
    """Query / Body 校验失败（FastAPI 422）统一转 1001 信封（docs/contracts.md §1）。"""
    resp = await client.get("/api/v1/problems?page=0")
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == 1001
    assert set(body) >= {"code", "message", "data"}

    resp = await client.get("/api/v1/problems?page_size=101")
    assert resp.json()["code"] == 1001

    resp = await client.post("/api/v1/problems", json={"title": "No Description"}, headers=admin_headers)
    assert resp.status_code == 400
    assert resp.json()["code"] == 1001

    resp = await client.post(
        "/api/v1/problems",
        json={
            "title": "No Background",
            "description": "D",
            "input_description": "I",
            "output_description": "O",
        },
        headers=admin_headers,
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 1001


@pytest.mark.asyncio
async def test_list_pagination_and_filters(client, admin_headers):
    for title in ("Alpha", "Beta", "Alpine"):
        problem = await _create_problem(client, admin_headers, title=title)
        # 直接置为已发布公开，绕过验题链路（链路另有用例覆盖）
        async with SessionLocal() as db:
            row = await db.get(Problem, uuid.UUID(problem["id"]))
            row.status = "published"
            row.verified_at = datetime.now()
            row.published_at = datetime.now()
            await db.commit()

    resp = await client.get("/api/v1/problems?page=1&page_size=2")
    body = resp.json()["data"]
    assert body["total"] == 3
    assert len(body["items"]) == 2
    assert body["page"] == 1 and body["page_size"] == 2

    resp = await client.get("/api/v1/problems?keyword=alp")
    assert resp.json()["data"]["total"] == 2  # Alpha / Alpine

    # 草稿不出现在公开列表
    await _create_problem(client, admin_headers, title="Hidden Draft")
    resp = await client.get("/api/v1/problems")
    assert all(item["title"] != "Hidden Draft" for item in resp.json()["data"]["items"])


@pytest.mark.asyncio
async def test_list_problems_solve_status(client, admin_headers, user_headers):
    """题库列表 solved 三态：已通过 / 已尝试未通过 / 未提交过；未登录恒缺省。"""
    pids: list[uuid.UUID] = []
    for title in ("Solve OK", "Solve Fail", "Solve Never"):
        data = await _create_problem(client, admin_headers, title=title)
        async with SessionLocal() as db:
            row = await db.get(Problem, uuid.UUID(data["id"]))
            row.status = "published"
            row.verified_at = datetime.now()
            row.published_at = datetime.now()
            await db.commit()
        pids.append(uuid.UUID(data["id"]))

    # 用户 p1 AC、p2 仅 WA、p3 未提交
    async with SessionLocal() as db:
        user = (
            await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))
        ).scalar_one()
        db.add(Submission(user_id=user.id, problem_id=pids[0], language="cpp17", code="ac", status="accepted"))
        db.add(Submission(user_id=user.id, problem_id=pids[1], language="cpp17", code="wa", status="wrong_answer"))
        await db.commit()

    resp = await client.get("/api/v1/problems", headers=user_headers)
    solved = {i["title"]: i["solved"] for i in resp.json()["data"]["items"]}
    assert solved["Solve OK"] is True
    assert solved["Solve Fail"] is False
    assert solved["Solve Never"] is None

    # 未登录：所有题 solved 恒为 null
    resp = await client.get("/api/v1/problems")
    assert all(i["solved"] is None for i in resp.json()["data"]["items"])


@pytest.mark.asyncio
async def test_list_problems_mine_published(client, admin_headers, user_headers):
    """题库中心 mine=true：仅本人已发布题目（含私有已发布）；匿名 401；非本人不可见。"""
    data = await _create_problem(client, admin_headers, title="My Private Published")
    async with SessionLocal() as db:
        row = await db.get(Problem, uuid.UUID(data["id"]))
        row.status = "published"
        row.visibility = "private"
        row.verified_at = datetime.now()
        row.published_at = datetime.now()
        await db.commit()

    # 创建者：mine=true 可见（私有已发布）
    resp = await client.get("/api/v1/problems?mine=true", headers=admin_headers)
    titles = [i["title"] for i in resp.json()["data"]["items"]]
    assert "My Private Published" in titles
    assert resp.json()["data"]["items"][0]["visibility"] == "private"

    # 默认中心列表：私有题不出现
    resp = await client.get("/api/v1/problems", headers=admin_headers)
    assert all(i["title"] != "My Private Published" for i in resp.json()["data"]["items"])

    # 非本人：mine=true 也看不到别人的私有题
    resp = await client.get("/api/v1/problems?mine=true", headers=user_headers)
    assert all(i["title"] != "My Private Published" for i in resp.json()["data"]["items"])

    # 匿名：401
    resp = await client.get("/api/v1/problems?mine=true")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_publish_blocked_when_cases_changed_after_verification(client, admin_headers, fake_storage):
    data = await _create_problem(client, admin_headers)
    pid = data["id"]
    cases_url = f"/api/v1/problems/{pid}/test-cases"

    resp = await client.put(
        cases_url,
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text

    # 模拟验题通过并显式生效：此后数据未再变更 → 无需重验
    await _pass_verification(pid)
    await _apply_pending(client, admin_headers, pid)
    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["needs_reverification"] is False

    # 再次编辑测试点：写入暂存集 → 必须重新验题，发布被阻断（生效集不受影响）
    resp = await client.put(
        cases_url,
        json={"cases": [{"name": "c2", "input": "3", "expected_output": "4"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text

    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["needs_reverification"] is True

    resp = await client.post(f"/api/v1/problems/{pid}/publish", headers=admin_headers)
    body = resp.json()
    assert body["code"] == 3002, body
    assert "重新验题" in body["message"]


@pytest.mark.asyncio
async def test_publish_requires_verification_and_cases(client, admin_headers, fake_storage):
    data = await _create_problem(client, admin_headers)

    resp = await client.post(f"/api/v1/problems/{data['id']}/publish", headers=admin_headers)
    assert resp.json()["code"] == 3002  # 未验题

    async with SessionLocal() as db:
        row = await db.get(Problem, data["id"])
        row.verified_at = datetime.now()  # 模拟曾经验题通过
        await db.commit()

    # 无任何测试点 → 3002（发布须至少 1 个生效测试点）
    resp = await client.post(f"/api/v1/problems/{data['id']}/publish", headers=admin_headers)
    assert resp.json()["code"] == 3002

    resp = await client.put(
        f"/api/v1/problems/{data['id']}/samples",
        json={"samples": [{"input": "1", "output": "2"}, {"input": "3", "output": "4"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0
    assert fake_storage.puts == []  # 样例只落库展示，不进对象存储（docs/contracts.md §7）

    # 仅样例仍不算正式测试点
    resp = await client.post(f"/api/v1/problems/{data['id']}/publish", headers=admin_headers)
    assert resp.json()["code"] == 3002

    resp = await client.put(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text

    # 暂存集须先经验题通过并显式生效才能发布
    await _pass_verification(data["id"])
    await _apply_pending(client, admin_headers, data["id"])
    resp = await client.post(f"/api/v1/problems/{data['id']}/publish", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["status"] == "published"

    # 归档后不可编辑、不可重写测试点、列表不可见
    resp = await client.post(f"/api/v1/problems/{data['id']}/archive", headers=admin_headers)
    assert resp.json()["code"] == 0
    resp = await client.put(f"/api/v1/problems/{data['id']}", json={"title": "X"}, headers=admin_headers)
    assert resp.json()["code"] == 3002
    resp = await client.put(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"cases": [{"name": "c", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 3002  # 归档后编辑统一 3002（docs/contracts.md §7.9）
    resp = await client.put(
        f"/api/v1/problems/{data['id']}/samples",
        json={"samples": []},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 3002  # 归档题目同样不可改样例
    resp = await client.get("/api/v1/problems")
    assert all(item["id"] != data["id"] for item in resp.json()["data"]["items"])

    # 非管理角色不可归档他人题目
    resp = await client.post(f"/api/v1/problems/{uuid.uuid4()}/archive", headers=admin_headers)
    assert resp.json()["code"] == 3001


@pytest.mark.asyncio
async def test_samples_change_requires_reverification(client, admin_headers, fake_storage):
    """样例变更（samples_updated_at 晚于 verified_at）同样触发重验门禁。"""
    data = await _create_problem(client, admin_headers)
    pid = data["id"]

    resp = await client.put(
        f"/api/v1/problems/{pid}/test-cases",
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0

    # 模拟验题通过：暂存集标记已验（verified_at 晚于当前样例更新）
    await _pass_verification(pid)
    await _apply_pending(client, admin_headers, pid)

    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["needs_reverification"] is False

    # 样例变更后把 verified_at 回拨到过去（模拟时间流逝）→ 须重新验题，发布被阻断
    resp = await client.put(
        f"/api/v1/problems/{pid}/samples",
        json={"samples": [{"input": "9", "output": "9"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0

    async with SessionLocal() as db:
        await db.execute(
            text("UPDATE problems SET verified_at = now() - interval '1 minute' WHERE id = :pid"),
            {"pid": pid},
        )
        await db.commit()

    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["needs_reverification"] is True

    resp = await client.post(f"/api/v1/problems/{pid}/publish", headers=admin_headers)
    body = resp.json()
    assert body["code"] == 3002, body
    assert "重新验题" in body["message"]

    # 样例类重验不涉及暂存集：验题通过刷新 verified_at 即解除门禁（无应用动作）
    async with SessionLocal() as db:
        await db.execute(
            text("UPDATE problems SET verified_at = now() + interval '2 hour' WHERE id = :pid"),
            {"pid": pid},
        )
        await db.commit()
    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    detail = resp.json()["data"]
    assert detail["needs_reverification"] is False
    assert detail["samples"] == [
        {"name": "sample1", "input": "9", "output": "9", "explanation": ""}
    ]

    resp = await client.post(f"/api/v1/problems/{pid}/publish", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text


@pytest.mark.asyncio
async def test_note_and_sample_explanation_roundtrip(client, admin_headers):
    """题面说明（note）与样例解释（explanation）读写链路（docs/contracts.md §7）。"""
    resp = await client.post(
        "/api/v1/problems",
        json={
            "title": "N",
            "background": "B",
            "description": "D",
            "input_description": "I",
            "output_description": "O",
            "note": "提示：本题数据保证 A, B < 2^63",
        },
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    data = resp.json()["data"]

    detail = (await client.get(f"/api/v1/problems/{data['id']}", headers=admin_headers)).json()["data"]
    assert detail["note"] == "提示：本题数据保证 A, B < 2^63"

    # PUT 置空字符串 → 清空为 NULL（前端「删除说明」语义）
    resp = await client.put(f"/api/v1/problems/{data['id']}", json={"note": ""}, headers=admin_headers)
    assert resp.json()["code"] == 0
    detail = (await client.get(f"/api/v1/problems/{data['id']}", headers=admin_headers)).json()["data"]
    assert detail["note"] is None

    # 未填写说明的题目 note 恒为 None（存量行为不变）
    other = await _create_problem(client, admin_headers)
    detail = (await client.get(f"/api/v1/problems/{other['id']}", headers=admin_headers)).json()["data"]
    assert detail["note"] is None


@pytest.mark.asyncio
async def test_sample_explanation_roundtrip(client, admin_headers, fake_storage):
    """样例解释随 samples 落库与展示；空解释不落键、输出恒为空字符串。"""
    data = await _create_problem(client, admin_headers)
    pid = data["id"]

    resp = await client.put(
        f"/api/v1/problems/{pid}/samples",
        json={
            "samples": [
                {"input": "1 2", "output": "3", "explanation": "1+2=3"},
                {"input": "4 5", "output": "9"},
            ]
        },
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0

    detail = (await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)).json()["data"]
    assert detail["samples"] == [
        {"name": "sample1", "input": "1 2", "output": "3", "explanation": "1+2=3"},
        {"name": "sample2", "input": "4 5", "output": "9", "explanation": ""},
    ]

    # 仅解释变更同样更新 samples_updated_at（触发重验门禁的口径与样例一致）
    resp = await client.put(
        f"/api/v1/problems/{pid}/samples",
        json={"samples": [{"input": "1 2", "output": "3", "explanation": ""}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0
    detail = (await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)).json()["data"]
    assert detail["samples"] == [
        {"name": "sample1", "input": "1 2", "output": "3", "explanation": ""}
    ]


@pytest.mark.asyncio
async def test_verification_submission_requires_invite_or_manage_role(
    client, admin_headers, user_headers, fake_storage
):
    """验题提交鉴权：无邀请链接仅题目管理角色可提交，普通用户被拒。"""
    data = await _create_problem(client, admin_headers)
    problem_id = data["id"]

    # 发起验题（不带邀请链接，创建空白 pending 记录）
    resp = await client.post(f"/api/v1/problems/{problem_id}/verify", json={}, headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    assert "invite" not in resp.json()["data"]

    # 普通用户（非出题人 / 管理角色）无邀请链接 → 403
    resp = await client.post(
        f"/api/v1/problems/{problem_id}/verify",
        json={"code": "print(1)", "language": "python3.12"},
        headers=user_headers,
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == AUTH_FORBIDDEN

    # 管理角色自行验题 → 成功
    resp = await client.post(
        f"/api/v1/problems/{problem_id}/verify",
        json={"code": "print(1)", "language": "python3.12"},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    submission_id = resp.json()["data"]["submission_id"]

    async with SessionLocal() as db:
        submission = (
            await db.execute(select(Submission).where(Submission.id == uuid.UUID(submission_id)))
        ).scalar_one()
        assert submission.submit_type == "verify"

        submission.status = "accepted"
        from app.services.problem import complete_verification

        await complete_verification(
            db, submission.verification_id, passed=True, verifier_id=submission.user_id
        )
        await db.commit()

        problem = await db.get(Problem, uuid.UUID(problem_id))
        assert problem.is_verified is True
        assert str(problem.verified_by) == str(submission.user_id)


@pytest.mark.asyncio
async def test_verification_submission_rejects_bad_or_cross_problem_invite(
    client, admin_headers, user_headers, fake_storage
):
    """邀请链接必须存在、未过期且与题目匹配；链接不绑定具体验题人。"""
    data = await _create_problem(client, admin_headers)
    problem_id = data["id"]
    resp = await client.post(
        f"/api/v1/problems/{problem_id}/verify",
        json={"invite_expires_hours": 24},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text

    other = await _create_problem(client, admin_headers, title="A+B Problem 2")
    resp = await client.post(
        f"/api/v1/problems/{other['id']}/verify",
        json={"invite_expires_hours": 24},
        headers=admin_headers,
    )
    other_token = resp.json()["data"]["invite"]["token"]

    for token in ("not-a-real-token", "", other_token):
        resp = await client.post(
            f"/api/v1/problems/{problem_id}/verify",
            json={"invite_token": token, "code": "print(1)", "language": "python3.12"},
            headers=user_headers,
        )
        assert resp.status_code == 403, (token, resp.text)
        assert resp.json()["code"] == AUTH_FORBIDDEN


@pytest.mark.asyncio
async def test_verification_invite_flow_and_writeback(client, admin_headers, user_headers, fake_storage, monkeypatch):
    data = await _create_problem(client, admin_headers)
    problem_id = data["id"]

    # 发起验题（邀请模式）
    resp = await client.post(
        f"/api/v1/problems/{problem_id}/verify",
        json={"invite_expires_hours": 24},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    invite_token = resp.json()["data"]["invite"]["token"]

    # 重复发起 → 幂等复用同一邀请链接（不再报 3003）
    resp = await client.post(
        f"/api/v1/problems/{problem_id}/verify",
        json={"invite_expires_hours": 24},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["invite"]["token"] == invite_token

    # 公开解析邀请链接（返回题面与样例供受邀人查看）
    resp = await client.get(f"/api/v1/verify-invites/{invite_token}")
    parsed = resp.json()["data"]
    assert parsed["problem_id"] == problem_id
    assert parsed["problem_title"] == "A+B Problem"
    assert parsed["background"] == "经典入门题"
    assert parsed["description"]
    assert isinstance(parsed["samples"], list)

    # 受邀人提交验题代码（凭 token，无需特定角色）
    resp = await client.post(
        f"/api/v1/problems/{problem_id}/verify",
        json={"invite_token": invite_token, "code": "print(1)", "language": "python3.12"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    submission_id = resp.json()["data"]["submission_id"]

    async with SessionLocal() as db:
        submission = (
            await db.execute(select(Submission).where(Submission.id == uuid.UUID(submission_id)))
        ).scalar_one()
        assert submission.submit_type == "verify"
        assert submission.verification_id is not None

        # 模拟判题通过后的回写
        submission.status = "accepted"
        from app.services.problem import complete_verification

        await complete_verification(
            db, submission.verification_id, passed=True, verifier_id=submission.user_id
        )
        await db.commit()

        problem = await db.get(Problem, uuid.UUID(problem_id))
        assert problem.is_verified is True
        assert problem.verified_by == submission.user_id
        assert problem.verified_at is not None

    # 通过后可发布
    resp = await client.post(f"/api/v1/problems/{problem_id}/publish", headers=admin_headers)
    assert resp.json()["code"] == 3002  # 缺正式测试点

    resp = await client.put(
        f"/api/v1/problems/{problem_id}/test-cases",
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0

    # 测试点在验题通过后变更：模拟重新验题通过并显式生效
    await _pass_verification(problem_id)
    await _apply_pending(client, admin_headers, problem_id)

    resp = await client.post(f"/api/v1/problems/{problem_id}/publish", headers=admin_headers)
    assert resp.json()["code"] == 0


@pytest.mark.asyncio
async def test_submission_history_and_detail(client, admin_headers, user_headers, fake_storage, monkeypatch):
    data = await _create_problem(client, admin_headers)
    async with SessionLocal() as db:
        row = await db.get(Problem, data["id"])
        row.status = "published"
        row.verified_at = datetime.now()
        await db.commit()

    resp = await client.post(
        "/api/v1/submissions",
        json={"problem_id": data["id"], "language": "cpp17", "code": "int main(){}"},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    submission_id = resp.json()["data"]["submission_id"]

    # 提交历史（本人）
    resp = await client.get(f"/api/v1/submissions?problem_id={data['id']}", headers=admin_headers)
    history = resp.json()["data"]
    assert history["total"] == 1
    assert history["items"][0]["status"] in {"pending", "judging"}
    assert history["items"][0]["score"] is not None

    status_url = f"/api/v1/submissions/{submission_id}/status"
    response = await client.get(status_url, headers=admin_headers)
    assert response.json()["data"] == {"status": history["items"][0]["status"]}
    denied = await client.get(status_url, headers=user_headers)
    assert denied.status_code == 404
    assert denied.json()["code"] == 3001

    # 详情含代码与测试点明细骨架
    resp = await client.get(f"/api/v1/submissions/{submission_id}", headers=admin_headers)
    detail = resp.json()["data"]
    assert detail["code"] == "int main(){}"
    assert detail["language"] == "cpp17"
    assert detail["nickname"] == "管理员"
    assert uuid.UUID(detail["user_id"])
    assert isinstance(detail["cases"], list)
    assert detail["score"] is not None

    # 他人不可读
    resp = await client.get(f"/api/v1/submissions/{submission_id}", headers=user_headers)
    assert resp.json()["code"] == 3001

    # 草稿题目不可被普通用户提交
    draft = await _create_problem(client, admin_headers, visibility="private")
    resp = await client.post(
        "/api/v1/submissions",
        json={"problem_id": draft["id"], "language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 2003


@pytest.mark.asyncio
async def test_submission_lists_defer_large_fields(client, admin_headers, fake_storage):
    """提交列表三种视图都不读 code / error_message（仅详情按需加载）。"""
    from sqlalchemy import inspect

    from app.access import SubmissionPolicy
    from app.repositories.submission import SubmissionRepository

    data = await _create_problem(client, admin_headers)
    pid = uuid.UUID(data["id"])
    async with SessionLocal() as db:
        row = await db.get(Problem, pid)
        row.status = "published"
        row.verified_at = datetime.now(timezone.utc)
        await db.commit()

    resp = await client.post(
        "/api/v1/submissions",
        json={"problem_id": data["id"], "language": "cpp17", "code": "int main(){}"},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text

    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "admin@pigeonoj.dev"))).scalar_one().id
        repo = SubmissionRepository(db)
        mine, _ = await repo.list_for_user(uid, None, None, 1, 20)
        by_problem, _ = await repo.list_for_problem(
            pid, None, None, None, None, 1, 20,
            access=SubmissionPolicy.management_filter(site_admin=True, viewer_id=uid),
        )
        admin_rows, _ = await repo.list_all_for_admin(
            submit_type=None, user_id=None, problem_id=None, status=None,
            language=None, keyword=None, page=1, page_size=20,
        )
    assert mine and by_problem and admin_rows
    for submission in (mine[0], by_problem[0][0], admin_rows[0].submission):
        unloaded = inspect(submission).unloaded
        assert "code" in unloaded
        assert "error_message" in unloaded


@pytest.mark.asyncio
async def test_problem_list_projection_covers_summary_fields(client, admin_headers):
    """题库列表显式投影覆盖摘要与验题标记依赖列，且不加载题面大字段。"""
    from app.access import ProblemVisibilityFilter
    from app.enums import ProblemScope
    from app.repositories.problem import ProblemRepository
    from app.schemas.problem import ProblemQuery, ProblemSummary

    data = await _create_problem(client, admin_headers, title="投影题")
    async with SessionLocal() as db:
        row = await db.get(Problem, uuid.UUID(data["id"]))
        row.status = "published"
        row.verified_at = datetime.now(timezone.utc)
        await db.commit()
        uid = (await db.execute(select(User).where(User.email == "admin@pigeonoj.dev"))).scalar_one().id
        visible = ProblemVisibilityFilter(viewer_id=uid, see_all=True)
        rows, total = await ProblemRepository(db).list_published(
            ProblemQuery(scope=ProblemScope.MINE), visible=visible
        )
    assert total >= 1
    projected = next(row for row in rows if row.title == "投影题")
    for field in (
        "id", "title", "time_limit_ms", "memory_limit_mb", "status", "visibility",
        "is_verified", "created_at", "difficulty", "verified_at",
        "samples_updated_at", "pending_case_ids", "pending_spj_oss_id",
    ):
        assert hasattr(projected, field), field
    assert not hasattr(projected, "description")
    assert not hasattr(projected, "solution")
    assert not hasattr(projected, "samples")
    summary = ProblemSummary.model_validate(projected)
    assert summary.id == projected.id
    assert summary.is_verified is True


@pytest.mark.asyncio
async def test_problem_submissions_manage_view(client, admin_headers, user_headers):
    """题目管理视角全员提交：题目管理角色可见所有人提交（含提交人昵称），
    非管理角色 403；支持状态 / 昵称 / 语言过滤（docs/contracts.md §10）。"""
    data = await _create_problem(client, admin_headers)
    pid = data["id"]
    async with SessionLocal() as db:
        row = await db.get(Problem, uuid.UUID(pid))
        row.status = "published"
        row.verified_at = datetime.now()
        await db.commit()

    # 两个用户各交一题
    for headers, lang in ((admin_headers, "cpp17"), (user_headers, "python3.12")):
        resp = await client.post(
            "/api/v1/submissions",
            json={"problem_id": pid, "language": lang, "code": "int main(){}"},
            headers=headers,
        )
        assert resp.json()["code"] == 0, resp.text

    # 管理角色可见全员提交（含昵称），提交时间倒序
    resp = await client.get(f"/api/v1/problems/{pid}/submissions", headers=admin_headers)
    body = resp.json()
    assert body["code"] == 0, body
    assert body["data"]["total"] == 2
    nicknames = {item["nickname"] for item in body["data"]["items"]}
    assert nicknames == {"管理员", "普通用户"}
    assert all(item["user_id"] and item["language"] in {"cpp17", "python3.12"} for item in body["data"]["items"])

    # 状态过滤
    resp = await client.get(
        f"/api/v1/problems/{pid}/submissions?status=accepted", headers=admin_headers
    )
    assert resp.json()["data"]["total"] == 0
    resp = await client.get(
        f"/api/v1/problems/{pid}/submissions?status=pending", headers=admin_headers
    )
    assert resp.json()["data"]["total"] == 2

    # 昵称关键字 / 语言过滤
    resp = await client.get(
        f"/api/v1/problems/{pid}/submissions?keyword={urllib.parse.quote('普通')}",
        headers=admin_headers,
    )
    data_body = resp.json()["data"]
    assert data_body["total"] == 1
    assert data_body["items"][0]["nickname"] == "普通用户"
    resp = await client.get(
        f"/api/v1/problems/{pid}/submissions?language=python3.12", headers=admin_headers
    )
    data_body = resp.json()["data"]
    assert data_body["total"] == 1
    assert data_body["items"][0]["nickname"] == "普通用户"

    # 提交类型过滤
    resp = await client.get(
        f"/api/v1/problems/{pid}/submissions?submit_type=practice", headers=admin_headers
    )
    assert resp.json()["data"]["total"] == 2
    resp = await client.get(
        f"/api/v1/problems/{pid}/submissions?submit_type=contest", headers=admin_headers
    )
    assert resp.json()["data"]["total"] == 0

    # 非管理角色越权 → 2003；题目不存在 → 3001
    resp = await client.get(
        f"/api/v1/problems/{uuid.uuid4()}/submissions", headers=admin_headers
    )
    assert resp.json()["code"] == 3001
    resp = await client.get(f"/api/v1/problems/{pid}/submissions", headers=user_headers)
    assert resp.json()["code"] == 2003


@pytest.mark.asyncio
async def test_problem_submission_detail_manage_view(client, admin_headers, user_headers, fake_storage):
    """题目管理视角提交详情（统一入口）：管理权限 + 归属校验后复用判题装配；
    非管理角色 403，跨题目归属 3001（docs/contracts.md §10）。"""
    data = await _create_problem(client, admin_headers)
    other = await _create_problem(client, admin_headers)
    pid = data["id"]
    async with SessionLocal() as db:
        for row_id in (pid, other["id"]):
            row = await db.get(Problem, uuid.UUID(row_id))
            row.status = "published"
            row.verified_at = datetime.now()
        await db.commit()

    resp = await client.post(
        "/api/v1/submissions",
        json={"problem_id": pid, "language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    sid = resp.json()["data"]["submission_id"]

    # 管理角色可读他人提交详情（含代码与测试点明细骨架）
    resp = await client.get(
        f"/api/v1/problems/{pid}/submissions/{sid}", headers=admin_headers
    )
    body = resp.json()
    assert body["code"] == 0, body
    assert body["data"]["code"] == "int main(){}"
    assert body["data"]["nickname"] == "普通用户"
    assert uuid.UUID(body["data"]["user_id"])
    assert isinstance(body["data"]["cases"], list)

    # 提交不属于该题目 → 3001
    resp = await client.get(
        f"/api/v1/problems/{other['id']}/submissions/{sid}", headers=admin_headers
    )
    assert resp.json()["code"] == 3001

    # 非管理角色（即使提交者本人也走管理端点权限）→ 2003
    resp = await client.get(
        f"/api/v1/problems/{pid}/submissions/{sid}", headers=user_headers
    )
    assert resp.json()["code"] == 2003


@pytest.mark.asyncio
async def test_submission_detail_cases_follow_judged_order(client, admin_headers):
    """提交详情测试点按判定集顺序展示（回归：旧实现按结果行 UUID 主键排序导致乱序；
    无测试点引用的历史行排尾）。"""
    from app.services.judge import SubmissionService

    async with SessionLocal() as db:
        admin = (
            await db.execute(select(User).where(User.email == "admin@pigeonoj.dev"))
        ).scalar_one()
        case_ids = [uuid.uuid4() for _ in range(3)]
        problem = Problem(
            title="P-order", description="D", owner_id=admin.id,
            status="published", visibility="public", verified_at=datetime.now(),
            active_case_ids=[str(case_ids[2]), str(case_ids[0]), str(case_ids[1])],
        )
        db.add(problem)
        await db.flush()
        for i, cid in enumerate(case_ids):
            db.add(TestCase(
                id=cid, problem_id=problem.id, name=f"c{i + 1}",
                input_oss_id=f"cases/{cid}.in",
                expected_output_oss_id=f"cases/{cid}.out",
                sort_order=i + 1,
            ))
        submission = Submission(
            user_id=admin.id, problem_id=problem.id, language="cpp17",
            code="x", status="accepted",
        )
        db.add(submission)
        await db.flush()
        # 结果行按与判定集不同的顺序落库（行主键为随机 UUID，不得影响展示顺序）
        for cid in case_ids:
            db.add(SubmissionTestCaseResult(
                submission_id=submission.id, test_case_id=cid, status="accepted", score=33,
            ))
        db.add(SubmissionTestCaseResult(
            submission_id=submission.id, test_case_id=None, status="system_error", score=0,
        ))
        await db.commit()

        detail = await SubmissionService(db).build_detail(submission)
    assert [c.case_name for c in detail.cases] == ["c3", "c1", "c2", None]
    # 运行输出不再随详情回传（避免历史巨型对象被按需读出）
    assert all(c.output is None for c in detail.cases)


@pytest.mark.asyncio
async def test_replace_cases_keeps_history_results(client, admin_headers, fake_storage):
    """回归（行不可变版本化）：全量替换只改写暂存集，旧行退役留档，
    历史判题结果的 test_case_id 外键恒有效（不再置空）。"""
    data = await _create_problem(client, admin_headers)
    pid = uuid.UUID(data["id"])
    resp = await client.put(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0

    # 模拟一次已完成判题的提交：结果行引用当前测试点
    async with SessionLocal() as db:
        case = (await db.execute(select(TestCase).where(TestCase.problem_id == pid))).scalars().one()
        old_case_id = case.id
        user_id = (await db.execute(select(User).limit(1))).scalar_one().id
        submission = Submission(
            user_id=user_id, problem_id=pid, language="cpp17",
            code="int main(){}", status="accepted",
        )
        db.add(submission)
        await db.flush()
        db.add(SubmissionTestCaseResult(
            submission_id=submission.id, test_case_id=case.id, status="accepted",
        ))
        await db.commit()

    # 全量替换：目标状态写入暂存集，旧行不删除、仅退役
    resp = await client.put(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"cases": [{"name": "c2", "input": "3", "expected_output": "4"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text

    async with SessionLocal() as db:
        # 历史结果保留且 test_case_id 仍指向退役的原始行（可回溯判题依据）
        row = (await db.execute(select(SubmissionTestCaseResult))).scalars().one()
        assert row.test_case_id == old_case_id
        # 原始行仍在表中（永不物理删除），新版本行为另一行
        remaining = (
            await db.execute(select(TestCase).where(TestCase.problem_id == pid))
        ).scalars().all()
        assert {str(r.id) for r in remaining} >= {str(old_case_id)}
        assert len(remaining) == 2


@pytest.mark.asyncio
async def test_detail_reads_back_case_contents(client, admin_headers, fake_storage):
    """回归：测试点独立端点回读内容（而非 MinIO 对象 key）；详情不携带测试点。"""
    data = await _create_problem(client, admin_headers)
    resp = await client.put(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0

    resp = await client.get(f"/api/v1/problems/{data['id']}", headers=admin_headers)
    assert "test_cases" not in resp.json()["data"]

    cases = await _get_cases(client, admin_headers, data["id"])
    assert len(cases) == 1
    assert cases[0]["input"] == "1"
    assert cases[0]["expected_output"] == "2"


@pytest.mark.asyncio
async def test_test_cases_endpoint_manager_only(client, admin_headers, user_headers, fake_storage):
    """测试点独立端点权限：普通用户 2003（含端点不存在于其视角）；创建者 / admin 可读。"""
    data = await _create_problem(client, admin_headers)
    resp = await client.put(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0

    # 普通用户读测试点 → 2003
    resp = await client.get(f"/api/v1/problems/{data['id']}/test-cases", headers=user_headers)
    assert resp.json()["code"] == 2003

    # 匿名读测试点 → 2001（未登录）
    resp = await client.get(f"/api/v1/problems/{data['id']}/test-cases")
    assert resp.json()["code"] == 2001

    # admin 可读，返回内容与 updated_at
    resp = await client.get(f"/api/v1/problems/{data['id']}/test-cases", headers=admin_headers)
    body = resp.json()["data"]
    assert len(body["cases"]) == 1
    assert body["cases"][0]["input"] == "1"


@pytest.mark.asyncio
async def test_patch_test_cases_incremental(client, admin_headers, fake_storage):
    """PATCH 增量语义：只改动提交的行；缺省字段内容不变；空补丁不触碰集合状态。"""
    data = await _create_problem(client, admin_headers)
    pid = uuid.UUID(data["id"])
    resp = await client.put(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"cases": [
            {"name": "c1", "input": "1", "expected_output": "2"},
            {"name": "c2", "input": "3", "expected_output": "4"},
        ]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0

    resp = await client.get(f"/api/v1/problems/{data['id']}/test-cases", headers=admin_headers)
    detail_cases = resp.json()["data"]["cases"]
    c1 = next(c for c in detail_cases if c["name"] == "c1")
    c2 = next(c for c in detail_cases if c["name"] == "c2")

    # 增量：仅改名 c1（input/expected_output 缺省 = 内容不变）+ 目标状态移除 c2
    resp = await client.patch(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={
            "upserts": [{"id": c1["id"], "name": "c1-renamed", "sort_order": 1}],
            "delete_ids": [c2["id"]],
        },
        headers=admin_headers,
    )
    body = resp.json()
    assert body["code"] == 0, resp.text
    returned = body["data"]["cases"]
    assert len(returned) == 1
    kept = returned[0]
    assert kept["name"] == "c1-renamed"
    assert kept["input"] == "1" and kept["expected_output"] == "2"  # 内容保持不变
    assert kept["staged"] is True
    assert kept["id"] != c1["id"]  # 行不可变：有效变更生成新版本行（origin_id 指回原行）

    # 空 PATCH：无任何行被触碰，updated_at 全部不变
    async with SessionLocal() as db:
        before = {str(r.id): r.updated_at for r in (
            await db.execute(select(TestCase).where(TestCase.problem_id == pid))).scalars().all()}
    resp = await client.patch(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"upserts": [], "delete_ids": []},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0
    async with SessionLocal() as db:
        after = {str(r.id): r.updated_at for r in (
            await db.execute(select(TestCase).where(TestCase.problem_id == pid))).scalars().all()}
    assert after == before


@pytest.mark.asyncio
async def test_patch_test_cases_clear_content(client, admin_headers, fake_storage):
    """回归：PATCH 显式空字符串 = 清空该侧内容（写空对象），缺省字段保持不变。"""
    data = await _create_problem(client, admin_headers)
    resp = await client.put(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0
    resp = await client.get(f"/api/v1/problems/{data['id']}/test-cases", headers=admin_headers)
    c1 = resp.json()["data"]["cases"][0]

    # 仅清空输入（显式空字符串），期望输出缺省 = 不变
    resp = await client.patch(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"upserts": [{"id": c1["id"], "input": "", "sort_order": 1}], "delete_ids": []},
        headers=admin_headers,
    )
    body = resp.json()
    assert body["code"] == 0, resp.text
    kept = body["data"]["cases"][0]
    assert kept["input"] == ""  # 真正清空，而非保留旧值 "1"
    assert kept["expected_output"] == "2"
    assert kept["id"] != c1["id"]  # 内容变更 → 新版本行

    # 两侧同时显式置空 → 1001（与新增路径「输入输出不能全空」一致）
    resp = await client.patch(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"upserts": [{"id": kept["id"], "input": "", "expected_output": ""}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001

    # 回读稳定：清空结果持久化，未触碰的期望输出不受影响
    again = (await _get_cases(client, admin_headers, data["id"]))[0]
    assert again["input"] == "" and again["expected_output"] == "2"


@pytest.mark.asyncio
async def test_staged_edit_does_not_touch_active_until_promotion(client, admin_headers, fake_storage):
    """暂存/生效分离：编辑只落暂存集；判题生效集与 data_version 在晋升前不变。"""
    data = await _create_problem(client, admin_headers)
    pid = uuid.UUID(data["id"])
    cases_url = f"/api/v1/problems/{data['id']}/test-cases"

    resp = await client.put(
        cases_url,
        json={"cases": [
            {"name": "c1", "input": "1", "expected_output": "2"},
            {"name": "c2", "input": "3", "expected_output": "4"},
        ]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0
    await _pass_verification(pid)
    await _apply_pending(client, admin_headers, pid)  # 首验通过并生效，生效集就位

    async def _active_ids() -> list[str]:
        async with SessionLocal() as db:
            row = await db.get(Problem, pid)
            return [str(v) for v in row.active_case_ids]

    resp = await client.get(f"/api/v1/problems/{data['id']}/test-cases", headers=admin_headers)
    detail_cases = resp.json()["data"]["cases"]
    active_snapshot = [c["id"] for c in detail_cases]
    assert active_snapshot == await _active_ids()

    from app.rpc.judge_jobs import compute_data_version
    from app.services.problem import list_active_cases

    def _fingerprint(rows) -> str:
        import hashlib

        latest = max((r.updated_at for r in rows), default=None)
        raw = f"{len(rows)}|{latest.isoformat() if latest else 'empty'}"
        return hashlib.sha256(raw.encode()).hexdigest()[:32]

    async with SessionLocal() as db:
        problem = await db.get(Problem, pid)
        _, judged = await compute_data_version(db, problem)
        assert [str(c.id) for c in judged] == active_snapshot
        version_active_before = _fingerprint(await list_active_cases(db, problem))

    # 仅修改 c1 的输入：生成新版本行进暂存集，c2 沿用原 id，生效集不动
    c1 = detail_cases[0]
    c2 = detail_cases[1]
    resp = await client.patch(
        cases_url,
        json={"upserts": [{"id": c1["id"], "input": "9"}], "delete_ids": []},
        headers=admin_headers,
    )
    body = resp.json()
    assert body["code"] == 0, resp.text
    cases = body["data"]["cases"]
    new_c1 = next(c for c in cases if c["name"] == "c1")
    new_c2 = next(c for c in cases if c["name"] == "c2")
    assert new_c1["id"] != c1["id"]
    assert new_c2["id"] == c2["id"]  # 未改动点沿用原 id
    assert all(c["staged"] for c in cases)

    async with SessionLocal() as db:
        row = await db.get(Problem, pid)
        assert [str(v) for v in row.active_case_ids] == active_snapshot  # 生效集未动
        pending_ids = [str(v) for v in row.pending_case_ids]
        assert pending_ids == [new_c1["id"], new_c2["id"]]
        assert row.case_status == "to_reverify"
        # 练习/比赛的判定集（生效集）不受暂存编辑影响；验题判定集为暂存集
        version_active_after = _fingerprint(await list_active_cases(db, row))
        assert version_active_after == version_active_before
        _, judged_after = await compute_data_version(db, row)
        assert [str(c.id) for c in judged_after] == active_snapshot
        _, judged_verify = await compute_data_version(db, row, verify=True)
        assert [str(c.id) for c in judged_verify] == pending_ids
        # 旧行退役留档：3 行（原 c1、原 c2、新 c1）
        total = len((
            await db.execute(select(TestCase).where(TestCase.problem_id == pid))
        ).scalars().all())
        assert total == 3

    resp = await client.get(f"/api/v1/problems/{data['id']}", headers=admin_headers)
    assert resp.json()["data"]["needs_reverification"] is True

    # 验题通过：仅标记「已验待生效」，生效集与练习判定集仍不动
    await _pass_verification(pid)
    async with SessionLocal() as db:
        row = await db.get(Problem, pid)
        assert row.pending_verified is True
        assert row.case_status == "verified"
        assert [str(v) for v in row.active_case_ids] == active_snapshot
    resp = await client.get(f"/api/v1/problems/{data['id']}", headers=admin_headers)
    assert resp.json()["data"]["needs_reverification"] is True  # 未显式生效前持续为真

    # 显式应用（点保存）→ 晋升，之后可发布
    await _apply_pending(client, admin_headers, pid)
    resp = await client.get(f"/api/v1/problems/{data['id']}", headers=admin_headers)
    assert resp.json()["data"]["needs_reverification"] is False
    promoted = await _get_cases(client, admin_headers, data["id"])
    assert [c["id"] for c in promoted] == [new_c1["id"], new_c2["id"]]
    assert all(c["staged"] is False for c in promoted)
    resp = await client.post(f"/api/v1/problems/{data['id']}/publish", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text


@pytest.mark.asyncio
async def test_delete_last_case_rejected(client, admin_headers, fake_storage):
    """目标状态不允许为空：删除最后一个测试点被拒绝，集合状态不被破坏。"""
    data = await _create_problem(client, admin_headers)
    cases_url = f"/api/v1/problems/{data['id']}/test-cases"
    resp = await client.put(
        cases_url,
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0
    case_id = (await _get_cases(client, admin_headers, data["id"]))[0]["id"]

    resp = await client.patch(
        cases_url,
        json={"upserts": [], "delete_ids": [case_id]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001

    # 拒绝后集合状态完好：独立端点仍能看到该测试点
    assert len(await _get_cases(client, admin_headers, data["id"])) == 1


@pytest.mark.asyncio
async def test_failed_verification_keeps_pending(client, admin_headers, user_headers, fake_storage):
    """验题失败：暂存集保留（继续编辑后可重验），生效集不变。"""
    data = await _create_problem(client, admin_headers)
    cases_url = f"/api/v1/problems/{data['id']}/test-cases"
    resp = await client.put(
        cases_url,
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0
    await _pass_verification(data["id"])
    await _apply_pending(client, admin_headers, data["id"])  # 生效集就位

    resp = await client.get(f"/api/v1/problems/{data['id']}/test-cases", headers=admin_headers)
    old_case = resp.json()["data"]["cases"][0]
    resp = await client.patch(
        cases_url,
        json={"upserts": [{"id": old_case["id"], "expected_output": "9"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0

    resp = await client.post(f"/api/v1/problems/{data['id']}/verify", json={}, headers=admin_headers)
    verification_id = resp.json()["data"]["verification_id"]

    from app.services.problem import complete_verification

    async with SessionLocal() as db:
        submission = (
            await db.execute(select(User).limit(1))
        ).scalar_one()
        await complete_verification(db, uuid.UUID(verification_id), passed=False, verifier_id=submission.id)
        await db.commit()

        problem = await db.get(Problem, uuid.UUID(data["id"]))
        assert problem.pending_case_ids is not None  # 暂存集保留
        assert [str(v) for v in problem.active_case_ids] == [old_case["id"]]  # 生效集不动
        assert problem.case_status == "to_reverify"
        assert problem.is_verified is True  # 历史验题事实不受失败影响


@pytest.mark.asyncio
async def test_patch_test_cases_rejects_unknown_and_conflicting_ids(client, admin_headers):
    data = await _create_problem(client, admin_headers)
    fake_id = str(uuid.uuid4())
    resp = await client.patch(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"upserts": [], "delete_ids": [fake_id]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 3001
    resp = await client.patch(
        f"/api/v1/problems/{data['id']}/test-cases",
        json={"upserts": [{"id": fake_id, "name": "x"}], "delete_ids": [fake_id]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001


@pytest.mark.asyncio
async def test_promote_endpoint_removed(client, admin_headers):
    """promote 通道已整体移除（团队题封闭，见 2026-08-24 决策记录）。"""
    data = await _create_problem(client, admin_headers)
    resp = await client.post(f"/api/v1/problems/{data['id']}/promote", headers=admin_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_spj_fields_rejected_on_update(client, admin_headers):
    """ProblemUpdate extra=forbid：spj/spj_code 字段不再可写。"""
    data = await _create_problem(client, admin_headers)
    resp = await client.put(
        f"/api/v1/problems/{data['id']}",
        json={"spj": True},
        headers=admin_headers,
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 1001  # 参数校验失败（extra 字段禁止）


@pytest.mark.asyncio
async def test_list_scope_mine_shows_own_private_problems(client, admin_headers, user_headers):
    """scope=mine：创建者可见自己的私有/草稿题；匿名 401；他人看不到。"""
    await _create_problem(client, admin_headers, title="My Private", visibility="private")
    await _create_problem(client, admin_headers, title="My Draft2")

    # 未登录 → 2001
    resp = await client.get("/api/v1/problems?scope=mine")
    assert resp.json()["code"] == 2001

    # owner（此处为 admin）能看到自己的全部题目，含草稿与私有
    resp = await client.get("/api/v1/problems?scope=mine", headers=admin_headers)
    data = resp.json()["data"]
    titles = {item["title"] for item in data["items"]}
    assert {"My Private", "My Draft2"} <= titles
    assert all(item["status"] in {"draft", "published", "archived"} for item in data["items"])

    # status 过滤叠加
    resp = await client.get("/api/v1/problems?scope=mine&status=draft", headers=admin_headers)
    assert resp.json()["data"]["total"] >= 2

    # 普通用户 scope=mine 只看到自己的（空），绝无他人私有题
    resp = await client.get("/api/v1/problems?scope=mine", headers=user_headers)
    items = resp.json()["data"]["items"]
    assert "My Private" not in {item["title"] for item in items}

    # 公开列表仍不含私有题
    resp = await client.get("/api/v1/problems", headers=user_headers)
    assert "My Private" not in {item["title"] for item in resp.json()["data"]["items"]}


@pytest.mark.asyncio
async def test_list_scope_mine_ownership_filter(client, admin_headers):
    """scope=mine 的 ownership 过滤（admin 全量视图）：solo=全站题 / org=组织题；
    team 与其它非法值一律 1001。"""
    org_id = await create_org(client, "归属过滤组织")
    await _create_problem(client, admin_headers, title="Solo Problem", visibility="public")

    # 直接种子一道组织题（owner=admin）
    async with SessionLocal() as db:
        uid = (
            await db.execute(select(User).where(User.email == "admin@pigeonoj.dev"))
        ).scalar_one().id

        org_problem = Problem(
            title="Org Problem",
            background="B",
            description="D",
            input_description="I",
            output_description="O",
            owner_id=uid,
            status="published",
            visibility="org_visible",
            org_id=uuid.UUID(org_id),
            verified_at=datetime.now(timezone.utc),
        )
        db.add(org_problem)
        await db.commit()

        org_problem_id = str(org_problem.id)

    # solo → 仅全站题（组织题 / 团队题不出现）
    resp = await client.get(
        "/api/v1/problems?scope=mine&ownership=solo", headers=admin_headers
    )
    assert resp.json()["code"] == 0, resp.text
    items = resp.json()["data"]["items"]
    titles = {it["title"] for it in items}
    assert "Solo Problem" in titles

    assert "Org Problem" not in titles

    # org → 仅组织题
    resp = await client.get(
        "/api/v1/problems?scope=mine&ownership=org", headers=admin_headers
    )
    assert resp.json()["code"] == 0, resp.text
    assert {it["id"] for it in resp.json()["data"]["items"]} == {org_problem_id}

    # team → 二元化后不再是合法来源，按非法值 1001
    resp = await client.get(
        "/api/v1/problems?scope=mine&ownership=team", headers=admin_headers
    )
    assert resp.json()["code"] == 1001

    # 非法值 → 1001
    resp = await client.get(
        "/api/v1/problems?scope=mine&ownership=bogus", headers=admin_headers
    )
    assert resp.json()["code"] == 1001


# ---- 标签体系 ----


async def _create_tag(client, admin_headers, name: str, color: str | None = None) -> dict:
    resp = await client.post(
        "/api/v1/admin/tags", json={"name": name, "color": color}, headers=admin_headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["code"] == 0
    return resp.json()["data"]


@pytest.mark.asyncio
async def test_tag_admin_crud_and_archive(client, admin_headers, user_headers):
    # 非管理员不可管理标签
    resp = await client.post("/api/v1/admin/tags", json={"name": "DP"}, headers=user_headers)
    assert resp.status_code == 403

    tag = await _create_tag(client, admin_headers, "动态规划", "#4098ec")
    assert tag["status"] == "active"

    # 重名 → 409 重复
    resp = await client.post("/api/v1/admin/tags", json={"name": " 动态规划 "}, headers=admin_headers)
    assert resp.json()["code"] != 0

    # 改名改色
    resp = await client.put(
        f"/api/v1/admin/tags/{tag['id']}", json={"name": "DP", "color": "#18a058"}, headers=admin_headers
    )
    body = resp.json()["data"]
    assert body["name"] == "DP" and body["color"] == "#18a058"

    # 公开激活列表可见
    resp = await client.get("/api/v1/problems/tags")
    assert [item["name"] for item in resp.json()["data"]] == ["DP"]

    # 归档后：管理列表仍在（状态 archived），公开列表消失
    resp = await client.post(f"/api/v1/admin/tags/{tag['id']}/archive", headers=admin_headers)
    assert resp.json()["data"]["status"] == "archived"
    resp = await client.get("/api/v1/problems/tags")
    assert resp.json()["data"] == []
    resp = await client.get("/api/v1/admin/tags", headers=admin_headers)
    # 管理列表为分页信封（items 数组）
    items = resp.json()["data"]["items"]
    names = {item["name"]: item["status"] for item in items}
    assert names["DP"] == "archived"


@pytest.mark.asyncio
async def test_problem_tag_assignment_and_filter(client, admin_headers):
    await _create_tag(client, admin_headers, "图论")
    await _create_tag(client, admin_headers, "入门")
    problem = await _create_problem(client, admin_headers, tags=["图论", "入门"])

    resp = await client.get(f"/api/v1/problems/{problem['id']}", headers=admin_headers)
    # 详情标签为对象数组（id/name/color），按名排序返回
    assert [tag["name"] for tag in resp.json()["data"]["tags"]] == ["入门", "图论"]

    # 编辑全量替换：清空再单挂一个
    resp = await client.put(
        f"/api/v1/problems/{problem['id']}", json={"tags": ["图论"]}, headers=admin_headers
    )
    resp = await client.get(f"/api/v1/problems/{problem['id']}", headers=admin_headers)
    assert [tag["name"] for tag in resp.json()["data"]["tags"]] == ["图论"]

    # 未知 / 归档标签名 → 1001
    resp = await client.put(
        f"/api/v1/problems/{problem['id']}", json={"tags": ["不存在"]}, headers=admin_headers
    )
    assert resp.json()["code"] == 1001
    archive_resp = await client.get("/api/v1/problems/tags")
    graph_id = next(i["id"] for i in archive_resp.json()["data"] if i["name"] == "图论")
    await client.post(f"/api/v1/admin/tags/{graph_id}/archive", headers=admin_headers)
    resp = await client.put(
        f"/api/v1/problems/{problem['id']}", json={"tags": ["图论"]}, headers=admin_headers
    )
    assert resp.json()["code"] == 1001

    # 发布 + 公开后，题库中心可按标签筛选
    async with SessionLocal() as db:
        row = await db.get(Problem, uuid.UUID(problem["id"]))
        row.status = "published"
        row.verified_at = datetime.now()
        row.published_at = datetime.now()
        await db.commit()
    resp = await client.get("/api/v1/problems?tag=图论")
    assert resp.json()["data"]["total"] == 1


@pytest.mark.asyncio
async def test_problem_multi_tag_filter(client, admin_headers):
    await _create_tag(client, admin_headers, "图论")
    await _create_tag(client, admin_headers, "入门")
    both = await _create_problem(client, admin_headers, tags=["图论", "入门"], title="共同标签")
    graph = await _create_problem(client, admin_headers, tags=["图论"], title="仅图论")
    junior = await _create_problem(client, admin_headers, tags=["入门"], title="仅入门")
    private = await _create_problem(
        client, admin_headers, tags=["图论", "入门"], title="私有共同标签", visibility="private"
    )
    async with SessionLocal() as db:
        for problem in (both, graph, junior, private):
            row = await db.get(Problem, uuid.UUID(problem["id"]))
            row.status = "published"
            row.verified_at = datetime.now()
            row.published_at = datetime.now()
        await db.commit()

    async def query(params):
        resp = await client.get("/api/v1/problems", params=params)
        assert resp.json()["code"] == 0, resp.text
        return resp.json()["data"]

    data = await query([("tag", "图论"), ("tag", "入门"), ("page_size", 1)])
    assert data["total"] == 1
    assert [item["id"] for item in data["items"]] == [both["id"]]
    assert (await query([("tag", "入门"), ("tag", "入门")]))["total"] == 2
    assert (await query({"tag": "图论"}))["total"] == 2
    assert (await query([("tag", "图论"), ("tag", "不存在")]))["total"] == 0
    assert (await query([("tag", "图论"), ("tag", "入门"), ("page", 2), ("page_size", 1)]))["items"] == []
    assert (await query({}))["total"] == 3


# ---- SPJ 特判程序管理（docs/contracts.md §7.5） ----

SPJ_CODE = "#include <bits/stdc++.h>\nint main(int argc, char** argv){ return 0; }\n"


async def _get_spj(client, headers, pid: str) -> dict:
    resp = await client.get(f"/api/v1/problems/{pid}/spj", headers=headers)
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]


@pytest.mark.asyncio
async def test_spj_crud_staged_semantics(client, admin_headers, fake_storage):
    """PUT 写暂存（清已验标记）/ GET 回读暂存优先 / DELETE 写暂存移除；生效集在晋升前不动。"""
    data = await _create_problem(client, admin_headers)
    pid = data["id"]

    # GET：未配置 → code=None、staged=False
    body = await _get_spj(client, admin_headers, pid)
    assert body == {"code": None, "staged": False}
    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["has_spj"] is False

    # PUT：写暂存
    resp = await client.put(f"/api/v1/problems/{pid}/spj", json={"code": SPJ_CODE}, headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    body = await _get_spj(client, admin_headers, pid)
    assert body == {"code": SPJ_CODE, "staged": True}
    # 生效集未变 → 详情仍非 SPJ 题；仅 SPJ 暂存也进入待验状态
    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["has_spj"] is False
    assert resp.json()["data"]["case_status"] == "to_verify"

    # 覆盖暂存（key 变化，旧暂存对象清理）
    code2 = SPJ_CODE + "// v2\n"
    await client.put(f"/api/v1/problems/{pid}/spj", json={"code": code2}, headers=admin_headers)
    assert (await _get_spj(client, admin_headers, pid))["code"] == code2

    # DELETE：暂存移除（非空暂存 → ''；幂等）
    resp = await client.delete(f"/api/v1/problems/{pid}/spj", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    body = await _get_spj(client, admin_headers, pid)
    assert body == {"code": None, "staged": True}
    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["case_status"] == "to_verify"
    resp = await client.delete(f"/api/v1/problems/{pid}/spj", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text


@pytest.mark.asyncio
async def test_spj_requires_manage_permission(client, admin_headers, user_headers):
    """SPJ 源码仅题目管理者可读写：普通用户 403、匿名 401。"""
    data = await _create_problem(client, admin_headers)
    pid = data["id"]
    for method, path, payload in (
        ("GET", f"/api/v1/problems/{pid}/spj", None),
        ("PUT", f"/api/v1/problems/{pid}/spj", {"code": SPJ_CODE}),
        ("DELETE", f"/api/v1/problems/{pid}/spj", None),
    ):
        resp = await client.request(method, path, json=payload, headers=user_headers)
        assert resp.status_code == 403, (method, resp.text)
        resp = await client.request(method, path, json=payload)
        assert resp.status_code == 401, (method, resp.text)


@pytest.mark.asyncio
async def test_spj_code_size_limit(client, admin_headers):
    """源码 ≤256KB UTF-8 字节，超出 1001。"""
    data = await _create_problem(client, admin_headers)
    resp = await client.put(
        f"/api/v1/problems/{data['id']}/spj",
        json={"code": "a" * (256 * 1024 + 1)},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001


@pytest.mark.asyncio
async def test_spj_apply_promotion_and_removal(client, admin_headers, fake_storage):
    """apply 单事务晋升：SPJ 覆盖 / '' 置 NULL；验题-晋升解耦全链路。"""
    data = await _create_problem(client, admin_headers)
    pid = data["id"]

    # 仅暂存 SPJ（无测试点暂存改动）：未验题不可晋升（3002）；状态进入待验
    await client.put(f"/api/v1/problems/{pid}/spj", json={"code": SPJ_CODE}, headers=admin_headers)
    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["case_status"] == "to_verify"
    resp = await client.post(f"/api/v1/problems/{pid}/test-cases/apply", headers=admin_headers)
    assert resp.json()["code"] == 3002

    # 验题通过 → 晋升：spj_oss_id 落生效、暂存清空
    await _pass_verification(pid)
    await _apply_pending(client, admin_headers, pid)
    body = await _get_spj(client, admin_headers, pid)
    assert body == {"code": SPJ_CODE, "staged": False}
    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["case_status"] == "empty"
    async with SessionLocal() as db:
        row = await db.get(Problem, uuid.UUID(pid))
        assert row.spj_oss_id and row.pending_spj_oss_id is None
    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["has_spj"] is True

    # 暂存移除 → 验题 → 晋升：生效置 NULL
    await client.delete(f"/api/v1/problems/{pid}/spj", headers=admin_headers)
    await _pass_verification(pid)
    await _apply_pending(client, admin_headers, pid)
    async with SessionLocal() as db:
        row = await db.get(Problem, uuid.UUID(pid))
        assert row.spj_oss_id is None and row.pending_spj_oss_id is None
    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["has_spj"] is False


@pytest.mark.asyncio
async def test_spj_only_staged_verification_marks_verified(client, admin_headers, fake_storage):
    """已生效测试点 + 仅暂存 SPJ：重验通过后 case_status=verified（驱动「使测试点生效」入口）。

    回归：SPJ 暂存改动不写 pending_case_ids，若 case_status 只按测试点集合推导，
    验题通过后仍是 to_reverify/ok，前端不显示生效入口且发布被 pending_spj 门禁卡死。
    """
    data = await _create_problem(client, admin_headers)
    pid = data["id"]

    # 先落一个生效测试点（首次验题 + apply）
    resp = await client.put(
        f"/api/v1/problems/{pid}/test-cases",
        json={"cases": [{"name": "c1", "input": "1", "expected_output": "2"}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    await _pass_verification(pid)
    await _apply_pending(client, admin_headers, pid)

    # 仅改 SPJ → 待重验，发布门禁拒绝
    resp = await client.put(
        f"/api/v1/problems/{pid}/spj", json={"code": SPJ_CODE}, headers=admin_headers
    )
    assert resp.json()["code"] == 0, resp.text
    detail = (await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)).json()["data"]
    assert detail["case_status"] == "to_reverify"
    assert detail["needs_reverification"] is True
    resp = await client.post(f"/api/v1/problems/{pid}/publish", headers=admin_headers)
    assert resp.json()["code"] == 3002

    # 先发起验题（创建 pending 记录），否则提交代码会 404「无进行中的验题记录」
    resp = await client.post(
        f"/api/v1/problems/{pid}/verify",
        json={"invite_expires_hours": 1},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text

    # 真实验题通过 → 已验待生效
    resp = await client.post(
        f"/api/v1/problems/{pid}/verify",
        json={"code": "print(1)", "language": "python3.12"},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    submission_id = resp.json()["data"]["submission_id"]
    async with SessionLocal() as db:
        submission = (
            await db.execute(
                select(Submission).where(Submission.id == uuid.UUID(submission_id))
            )
        ).scalar_one()
        submission.status = "accepted"
        from app.services.problem import complete_verification

        await complete_verification(
            db, submission.verification_id, passed=True, verifier_id=submission.user_id
        )
        await db.commit()

    detail = (await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)).json()["data"]
    assert detail["case_status"] == "verified"
    assert detail["is_verified"] is True

    # 晋升后可发布
    await _apply_pending(client, admin_headers, pid)
    resp = await client.post(f"/api/v1/problems/{pid}/publish", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text


@pytest.mark.asyncio
async def test_spj_apply_requires_pending_change(client, admin_headers):
    """无任何暂存改动（测试点与 SPJ 均无）→ apply 3002。"""
    data = await _create_problem(client, admin_headers)
    resp = await client.post(f"/api/v1/problems/{data['id']}/test-cases/apply", headers=admin_headers)
    assert resp.json()["code"] == 3002


@pytest.mark.asyncio
async def test_spj_reverification_and_publish_block(client, admin_headers):
    """SPJ 暂存改动触发重验口径：needs_reverification=true、publish 3002。"""
    data = await _create_problem(client, admin_headers)
    pid = data["id"]
    async with SessionLocal() as db:
        row = await db.get(Problem, uuid.UUID(pid))
        row.status = "published"
        row.verified_at = datetime.now(timezone.utc)
        await db.commit()

    await client.put(f"/api/v1/problems/{pid}/spj", json={"code": SPJ_CODE}, headers=admin_headers)
    resp = await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)
    assert resp.json()["data"]["needs_reverification"] is True
    resp = await client.post(f"/api/v1/problems/{pid}/publish", headers=admin_headers)
    assert resp.json()["code"] == 3002

    # scope=mine 列表 needs_reverification 同步透出
    resp = await client.get("/api/v1/problems?scope=mine", headers=admin_headers)
    item = next(it for it in resp.json()["data"]["items"] if it["id"] == pid)
    assert item["needs_reverification"] is True
