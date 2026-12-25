"""交付质量回归：P0/P1 已修复缺陷的守护用例。

覆盖：
- 管理后台团队列表（TeamProblemSetCases 缺失方法导致 500）
- 比赛编辑 IOI 分值保持
- 密码 UTF-8 字节上限（bcrypt 72 字节）
- 提交语言白名单 + user+problem 冷却
- 改密撤销其他会话
- 对象清理事务边界
- 团队比赛交题 / 团队题单的团队成员门
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from app.access import (
    AccessRequest,
    Action,
    Actor,
    ContestPolicy,
    Environment,
    ProblemSetPolicy,
)
from app.core import object_cleanup
from app.core.database import SessionLocal
from app.enums import ContestType, ProblemSetStatus, ProblemSetVisibility
from app.models.contest import ContestProblem

from tests.test_contests import _contest_payload, _seed_problem


class _NoTeamRoles:
    """空团队角色端口：显式表达「该用户不属于任何团队」。"""

    async def team_role_codes(self, user_id, team_id):  # noqa: ANN001
        return frozenset()


async def test_admin_teams_list(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    from tests.test_teams import _create_team, _org_admin_headers

    mentor, org_id = await _org_admin_headers(client)
    team = await _create_team(client, mentor, org_id, {"name": "创建者测试"})
    resp = await client.get("/api/v1/admin/teams", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    row = next(item for item in resp.json()["data"]["items"] if item["id"] == team["id"])
    detail = await client.get(f"/api/v1/admin/teams/{team['id']}", headers=admin_headers)
    assert row["creator_id"] == detail.json()["data"]["creator_id"]


async def test_admin_teams_filter_by_organization(
    client: httpx.AsyncClient, admin_headers: dict[str, str]
) -> None:
    from tests.test_teams import _create_team, _org_admin_headers

    mentor, org_id = await _org_admin_headers(client, "school-north@pigeonoj.dev")
    other, other_org_id = await _org_admin_headers(client, "school-south@pigeonoj.dev")
    a = await _create_team(client, mentor, org_id, {"name": "集训一队"})
    b = await _create_team(client, mentor, org_id, {"name": "集训二队"})
    await _create_team(client, other, other_org_id, {"name": "集训一队"})
    path = "/api/v1/admin/teams"

    for page in (1, 2):
        resp = await client.get(
            path, headers=admin_headers,
            params={"org_name": " SCHOOL-NORTH ", "page": page, "page_size": 1},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert data["total"] == 2
        assert [row["id"] for row in data["items"]] == [[b, a][page - 1]["id"]]

    resp = await client.get(
        path, headers=admin_headers,
        params={"org_name": "school-north", "keyword": "一队", "status": "active"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["total"] == 1
    assert [row["id"] for row in data["items"]] == [a["id"]]

    for org_name in ("school-missing", "%"):
        resp = await client.get(path, headers=admin_headers, params={"org_name": org_name})
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["total"] == 0

    resp = await client.get(path, headers=mentor, params={"org_name": "school-north"})
    assert resp.status_code == 403, resp.text


async def test_contest_edit_keeps_score(
    client: httpx.AsyncClient, admin_headers: dict[str, str]
) -> None:
    pid = await _seed_problem("编辑保分题")
    payload = _contest_payload(
        problems=[{"problem_id": pid, "score": 100}],
        rule="IOI",
        start_offset=3600,
        end_offset=7200,
        reg_start_offset=-7200,
        reg_end_offset=1800,
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=admin_headers)
    assert resp.status_code == 200, resp.text
    cid = resp.json()["data"]["id"]
    async with SessionLocal() as db:
        before = (
            await db.execute(select(ContestProblem.score).where(ContestProblem.contest_id == cid))
        ).scalar_one()
    resp = await client.put(
        f"/api/v1/contests/{cid}",
        json={"problems": [{"problem_id": pid, "score": 100}]},
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    async with SessionLocal() as db:
        after = (
            await db.execute(select(ContestProblem.score).where(ContestProblem.contest_id == cid))
        ).scalar_one()
    assert before == 100
    assert after == 100


async def test_contest_detail_uses_policy_capabilities(
    client: httpx.AsyncClient, admin_headers: dict[str, str], user_headers: dict[str, str]
) -> None:
    pid = await _seed_problem("权益位题")
    resp = await client.post(
        "/api/v1/contests",
        json=_contest_payload(problems=[{"problem_id": pid}]),
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    cid = resp.json()["data"]["id"]

    # 未报名用户：can_submit 必须来自 ContestPolicy.Action.SUBMIT 的 Capability
    resp = await client.get(f"/api/v1/contests/{cid}", headers=user_headers)
    assert resp.json()["data"]["can_submit"] is False

    # 进行中比赛：题解入口由 ContestScopePolicy 收起
    resp = await client.get(
        f"/api/v1/contests/{cid}/problems/{pid}", headers=admin_headers
    )
    assert resp.json()["data"]["can_view_editorial"] is False


async def test_change_password_rejects_long_utf8(
    client: httpx.AsyncClient, user_headers: dict[str, str]
) -> None:
    resp = await client.post(
        "/api/v1/auth/change-password",
        json={"old_password": "User@123", "new_password": "中" * 25},
        headers=user_headers,
    )
    assert resp.status_code == 400, resp.text


async def test_change_password_revokes_other_sessions(client: httpx.AsyncClient) -> None:
    login = {"email": "user@pigeonoj.dev", "password": "User@123"}
    r1 = await client.post("/api/v1/auth/login", json=login, headers={"User-Agent": "Device-A"})
    r2 = await client.post("/api/v1/auth/login", json=login, headers={"User-Agent": "Device-B"})
    headers1 = {"Authorization": f"Bearer {r1.json()['data']['token']}"}
    headers2 = {"Authorization": f"Bearer {r2.json()['data']['token']}"}

    resp = await client.post(
        "/api/v1/auth/change-password",
        json={"old_password": "User@123", "new_password": "NewPass@456"},
        headers=headers1,
    )
    assert resp.status_code == 200, resp.text
    assert (await client.get("/api/v1/users/me", headers=headers1)).status_code == 200
    assert (await client.get("/api/v1/users/me", headers=headers2)).status_code == 401


async def test_submission_language_and_cooldown(
    client: httpx.AsyncClient, user_headers: dict[str, str], monkeypatch
) -> None:
    from app.services.system_config import ConfigService

    original_get_category_configs = ConfigService.get_category_configs

    async def _get_category_configs(self, category, **kwargs):
        values = await original_get_category_configs(self, category, **kwargs)
        if category == "sandbox":
            values = {**values, "sandbox.cooldown_seconds": 2}
            if validate := kwargs.get("validate"):
                validate(values)
        return values

    monkeypatch.setattr(ConfigService, "get_category_configs", _get_category_configs)
    pid = await _seed_problem("提交频控题")
    body = {"problem_id": pid, "language": "cpp17", "code": "int main(){return 0;}"}
    first = await client.post("/api/v1/submissions", json=body, headers=user_headers)
    second = await client.post("/api/v1/submissions", json=body, headers=user_headers)
    bad = await client.post(
        "/api/v1/submissions",
        json={"problem_id": pid, "language": "no-such-lang", "code": "x"},
        headers=user_headers,
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 429, second.text
    assert bad.status_code == 400, bad.text


@pytest.mark.no_db
async def test_object_cleanup_commit_boundary(monkeypatch) -> None:
    import app.core.storage as storage_mod

    deleted: list[str] = []

    class FakeStorage:
        async def delete(self, key: str) -> None:
            deleted.append(key)

    monkeypatch.setattr(storage_mod, "get_storage", lambda: FakeStorage())
    object_cleanup.begin_object_cleanup()
    object_cleanup.schedule_object_cleanup(["keep-on-rollback"])
    object_cleanup.discard_object_cleanup()
    await object_cleanup.flush_object_cleanup()
    assert deleted == []

    object_cleanup.begin_object_cleanup()
    object_cleanup.schedule_object_cleanup(["drop-after-commit"])
    await object_cleanup.flush_object_cleanup()
    assert deleted == ["drop-after-commit"]


@pytest.mark.no_db
async def test_team_contest_submit_requires_membership() -> None:
    now = datetime.now(timezone.utc)
    actor = Actor(
        user=SimpleNamespace(id=uuid.uuid4()),
        is_admin=False,
        team_roles=_NoTeamRoles(),
    )
    contest = SimpleNamespace(
        contest_type=ContestType.TEAM,
        team_id=uuid.uuid4(),
        owner_id=uuid.uuid4(),
        start_time=now - timedelta(hours=1),
        end_time=now + timedelta(hours=1),
    )
    env = Environment.for_contest("running", now=now, registered=True)
    decision = await ContestPolicy().authorize(
        AccessRequest(
            actor=actor, resource=contest, action=Action.SUBMIT, environment=env
        )
    )
    assert decision.allowed is False


@pytest.mark.no_db
async def test_team_problem_set_owner_loses_access_without_membership() -> None:
    owner_id = uuid.uuid4()
    actor = Actor(
        user=SimpleNamespace(id=owner_id),
        is_admin=False,
        team_roles=_NoTeamRoles(),
    )
    problem_set = SimpleNamespace(
        team_id=uuid.uuid4(),
        owner_id=owner_id,
        status=ProblemSetStatus.ACTIVE,
        visibility=ProblemSetVisibility.TEAM_VISIBLE,
    )
    decision = await ProblemSetPolicy().authorize(
        AccessRequest(
            actor=actor,
            resource=problem_set,
            action=Action.VIEW,
            environment=Environment.empty(),
        )
    )
    assert decision.allowed is False