"""显式赛后题解权限与题面一致；团队借题不扩大裸题题解权限。"""
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.exceptions import APIError
from app.models.community import Solution
from app.models.contest import Contest, ContestInviteGrant, ContestProblem, ContestRegistration
from app.models.problem import Problem
from app.models.team import TeamMember
from app.models.user import User, UserRole

from .test_contests import _seed_problem
from .test_team_endpoints import _create_team, _org_admin_headers


def _contest(owner_id, now, *, team_id=None):
    return Contest(
        title="题解门控", owner_id=owner_id, contest_type="team" if team_id else "public",
        team_id=team_id, rule_type="ACM", start_time=now - timedelta(hours=1),
        end_time=now + timedelta(hours=1), register_start_time=now - timedelta(hours=3),
        register_end_time=now - timedelta(hours=2), status="running",
    )


def _paths(pid, sid):
    return [f"/api/v1/problems/{pid}/editorial", f"/api/v1/problems/{pid}/solutions",
            f"/api/v1/solutions/{sid}"]


async def test_private_contest_editorial_read_access(client, admin_headers, user_headers):
    pid = UUID(await _seed_problem("私有赛题", visibility="private"))
    other = UUID(await _seed_problem("无关题", visibility="private"))
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        admin = await db.scalar(select(User.id).where(User.email == "admin@pigeonoj.dev"))
        user = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        p = await db.get(Problem, pid)
        p.solution = "官方题解"
        c = _contest(admin, now)
        c.visibility = "unlisted"
        c.invite_token_hash = "a" * 64
        db.add(c)
        await db.flush()
        cid = c.id
        reg = ContestRegistration(contest_id=cid, user_id=user)
        s = Solution(problem_id=pid, user_id=admin, title="分享题解", content="分享正文", status="published")
        unrelated = Solution(problem_id=other, user_id=admin, title="另一题解", content="其他正文", status="published")
        db.add_all([ContestProblem(contest_id=cid, problem_id=pid, letter="A"), reg, s, unrelated,
                    ContestInviteGrant(contest_id=cid, user_id=user, token_hash="a" * 64)])
        await db.flush()
        sid, unrelated_id = s.id, unrelated.id
        await db.commit()
    paths = _paths(pid, sid)
    context = {"contest_id": str(cid)}
    for path in paths:
        assert (await client.get(path, headers=user_headers)).status_code == 403
        response = await client.get(path, headers=user_headers, params=context)
        assert response.json()["code"] == 3002, response.text
        assert (await client.get(path, params=context)).status_code == 404

    async with SessionLocal() as db:
        c = await db.get(Contest, cid)
        c.end_time = now - timedelta(seconds=1)
        c.status = "finished"
        await db.commit()
    for path in paths:
        response = await client.get(path, headers=user_headers, params=context)
        assert response.status_code == 200, response.text
        assert response.json()["code"] == 0
        assert (await client.get(path, headers=admin_headers, params=context)).status_code == 200
        assert (await client.get(path, headers=user_headers)).status_code == 403
    assert (await client.get(paths[0], params=context, headers=user_headers)).json()["data"]["solution"] == "官方题解"
    assert (await client.get(paths[2], params=context, headers=user_headers)).json()["data"]["content"] == "分享正文"

    # 借比赛授权能读题解，但不能读写裸题评论或发表题解。
    editorial = (await client.get(paths[0], params=context, headers=user_headers)).json()["data"]
    solution = (await client.get(paths[2], params=context, headers=user_headers)).json()["data"]
    assert editorial["can_create_solution"] is False
    assert all(solution[key] is False for key in (
        "can_view_comments", "can_comment", "can_report", "can_edit", "can_remove",
    ))
    comments = {"target_type": "solution", "target_id": str(sid)}
    assert (await client.get("/api/v1/comments", params=comments, headers=user_headers)).status_code == 403
    assert (await client.post("/api/v1/comments", json={**comments, "content": "评论"},
                              headers=user_headers)).status_code == 403
    assert (await client.post(paths[1], headers=user_headers,
                              json={"title": "题解", "content": "正文"})).status_code == 403
    # 直接权限仍保留：题目及题解作者可以管理本人题解、评论。
    editorial = (await client.get(paths[0], params=context, headers=admin_headers)).json()["data"]
    solution = (await client.get(paths[2], params=context, headers=admin_headers)).json()["data"]
    assert editorial["can_create_solution"] is True
    assert all(solution[key] is True for key in ("can_view_comments", "can_comment", "can_edit", "can_remove"))
    assert solution["can_report"] is False
    assert (await client.get("/api/v1/comments", params=comments, headers=admin_headers)).status_code == 200
    assert (await client.get(f"/api/v1/solutions/{unrelated_id}", headers=user_headers, params=context)).status_code == 404

    # 仅邀请资格并不能代替私有赛题的正式报名（赛后亦然）。
    async with SessionLocal() as db:
        reg = await db.scalar(select(ContestRegistration).where(ContestRegistration.contest_id == cid))
        reg.status = "cancelled"
        await db.commit()
    for path in paths:
        assert (await client.get(path, params=context, headers=user_headers)).status_code == 404


async def test_team_reference_editorial_flag_and_contest_access(client, user_headers):
    mentor, org = await _org_admin_headers(client)
    team_id = UUID(await _create_team(client, mentor, org, "团队题解"))
    # 公有转私有之后保留团队已建立的引用，普通成员没有题目管理权。
    from .test_team_endpoints import _seed_problem as seed
    pid = UUID(await seed("先公开后私有"))
    root = f"/api/v1/teams/{team_id}"
    response = await client.post(root + "/problems/references", headers=mentor, json={"problem_id": str(pid)})
    assert response.json()["code"] == 0, response.text
    ps = await client.post(root + "/problem-sets", headers=mentor, json={"title": "团队题解测试题单"})
    set_id = ps.json()["data"]["id"]
    arrange = await client.put(root + f"/problem-sets/{set_id}/items", headers=mentor, json={"items": [{"problem_id": str(pid)}]})
    assert arrange.json()["code"] == 0, arrange.text
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        admin = await db.scalar(select(User.id).where(User.email == "admin@pigeonoj.dev"))
        user = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        db.add_all([TeamMember(team_id=team_id, user_id=user),
                    UserRole(user_id=user, role_id=UUID("66666666-6666-6666-6666-666666666666"), scope="team", object_id=team_id)])
        p = await db.get(Problem, pid)
        p.solution = "团队引用源题解"
        c = _contest(admin, now, team_id=team_id)
        c.end_time = now - timedelta(seconds=1)
        c.status = "finished"
        db.add(c)
        await db.flush()
        cid = c.id
        solution = Solution(problem_id=pid, user_id=admin, title="团队赛题解", content="团队赛正文", status="published")
        db.add_all([ContestProblem(contest_id=cid, problem_id=pid, letter="A"),
                    ContestRegistration(contest_id=cid, user_id=user), solution])
        await db.flush()
        sid = solution.id
        await db.commit()
    paths = [root + f"/problems/{pid}", root + f"/problem-sets/{set_id}/problems/{pid}"]
    for path in paths:
        resp = await client.get(path, headers=user_headers)
        assert resp.json()["data"]["can_view_editorial"] is True, resp.text
    context = {"contest_id": str(cid)}
    bare = f"/api/v1/problems/{pid}/editorial"
    share = f"/api/v1/solutions/{sid}"
    assert (await client.get(bare, headers=user_headers, params=context)).json()["data"]["can_create_solution"]
    visible = (await client.get(share, headers=user_headers, params=context)).json()["data"]
    assert all(visible[key] is True for key in ("can_view_comments", "can_comment", "can_report"))
    assert (await client.get(share)).json()["data"]["can_view_comments"]
    assert not (await client.get(share)).json()["data"]["can_comment"]
    async with SessionLocal() as db:
        p = await db.get(Problem, pid)
        p.visibility = "private"
        await db.commit()
    for path in paths:
        resp = await client.get(path, headers=user_headers)
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["can_view_editorial"] is False
    assert (await client.get(bare, headers=user_headers)).status_code == 403
    response = await client.get(bare, headers=user_headers, params=context)
    assert response.status_code == 200
    assert response.json()["data"]["can_create_solution"] is False
    response = await client.get(share, headers=user_headers, params=context)
    assert response.status_code == 200
    assert not any(response.json()["data"][key] for key in ("can_view_comments", "can_comment", "can_report"))
    assert (await client.get("/api/v1/comments", params={"target_type": "solution", "target_id": str(sid)},
                             headers=user_headers)).status_code == 403
    await client.post(root + "/exit", headers=user_headers)
    assert (await client.get(bare, headers=user_headers, params={"contest_id": str(cid)})).status_code == 403


async def _editorial_policy_probe(*, org_problem, referenced, registered, running):
    """复用真实比赛/题目 ABAC，只替换数据库返回的行。"""
    from types import SimpleNamespace as N
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from app.access import AccessRequest, Action, Actor, ContestPolicy, ContestScopePolicy, Environment, PolicySet, ProblemPolicy
    from app.services.contest.base import ContestBase

    actor = Actor(user=N(id=uuid4()))
    pid, cid = uuid4(), uuid4()
    now = datetime.now(timezone.utc)
    problem = N(id=pid, owner_id=uuid4(), status="published", visibility="org_visible" if org_problem else "private",
                org_id=uuid4() if org_problem else None, in_team_org=referenced)
    contest = N(id=cid, owner_id=uuid4(), contest_type="public", team_id=None, visibility="listed",
                start_time=now-timedelta(hours=1), end_time=now+timedelta(hours=1) if running else now-timedelta(minutes=1))
    cases = ContestBase.__new__(ContestBase)
    cases._get_contest = AsyncMock(return_value=contest)
    cases._actor_for = AsyncMock(return_value=actor)
    cases._contest_environment = AsyncMock(return_value=Environment.for_contest(
        "running" if running else "finished", registered=registered, now=now))
    cases._contest_access = PolicySet(ContestPolicy(), ContestScopePolicy())
    cases.repo = N(list_contest_problems=AsyncMock(return_value=[(N(), problem)]))
    grant = await cases.editorial_grant(actor.user, cid, pid)
    assert grant.problem_id == pid and grant.user_id == actor.user.id
    if not org_problem:
        decision = await ProblemPolicy().authorize(AccessRequest(
            actor=actor, resource=problem, action=Action.VIEW,
            environment=grant.environment(actor.user, pid, Action.VIEW)))
        assert decision.allowed


@pytest.mark.no_db
async def test_contest_editorial_grant_rechecks_scope():
    await _editorial_policy_probe(org_problem=False, referenced=False, registered=True, running=False)
    for kwargs, status in [
        ({"org_problem": False, "referenced": False, "registered": False, "running": False}, 404),
        ({"org_problem": False, "referenced": False, "registered": True, "running": True}, 409),
        ({"org_problem": True, "referenced": False, "registered": True, "running": False}, 404),
    ]:
        with pytest.raises(APIError) as error:
            await _editorial_policy_probe(**kwargs)
        assert error.value.http_status == status
