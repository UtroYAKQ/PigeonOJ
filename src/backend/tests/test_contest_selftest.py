"""上下文自测与看题资格一致，不绕过原赛或虚拟赛时间窗。"""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from uuid import UUID

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.contest import Contest, ContestProblem, ContestRegistration, VirtualSession
from app.models.user import User
from app.schemas.judge import SelfTestResultOut
from app.services.judge import SelfTestService

from .test_contests import _contest_payload, _seed_problem


async def test_contest_context_selftest(client, admin_headers, user_headers, monkeypatch):
    run_once = AsyncMock(return_value=SelfTestResultOut(status="accepted", output="ok", time_used_ms=1))
    monkeypatch.setattr(SelfTestService, "run_once", run_once)
    public = await _seed_problem("公开自测")
    private = await _seed_problem("私有自测", visibility="private")
    other = await _seed_problem("不在比赛中的自测")
    body = {"language": "cpp17", "code": "int main(){}", "input": ""}
    created = await client.post("/api/v1/contests", headers=admin_headers,
        json=_contest_payload(problems=[{"problem_id": public}]))
    cid = created.json()["data"]["id"]
    root = f"/api/v1/contests/{cid}"
    url = f"{root}/problems/{private}/run-code"
    async with SessionLocal() as db:
        uid = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        db.add(ContestProblem(contest_id=UUID(cid), problem_id=UUID(private),
                              letter="B", sort_order=1, score=100))
        await db.commit()

    assert (await client.post(url, json=body, headers=user_headers)).status_code == 403
    run_once.assert_not_awaited()
    async with SessionLocal() as db:
        db.add(ContestRegistration(contest_id=UUID(cid), user_id=uid))
        await db.commit()
    assert (await client.post(f"/api/v1/problems/{private}/run-code", json=body,
                              headers=user_headers)).status_code == 403
    result = await client.post(url, json=body, headers=user_headers)
    assert result.json()["data"]["output"] == "ok", result.text
    assert (await client.post(f"{root}/problems/{other}/run-code", json=body,
                              headers=user_headers)).status_code == 404
    assert (await client.post(url, json={**body, "language": "not-a-language"},
                              headers=user_headers)).json()["code"] == 1001
    assert run_once.await_count == 1

    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        contest = await db.get(Contest, UUID(cid))
        contest.end_time = now - timedelta(seconds=60)
        await db.commit()
    created = await client.post(root + "/virtual-sessions", headers=user_headers)
    assert created.json()["code"] == 0, created.text
    sid = created.json()["data"]["id"]
    virtual_url = f"{root}/virtual-sessions/{sid}/problems/{private}/run-code"
    assert (await client.post(virtual_url, json=body, headers=user_headers)).json()["code"] == 0
    assert (await client.post(virtual_url, json=body, headers=admin_headers)).status_code == 404
    async with SessionLocal() as db:
        session = await db.get(VirtualSession, UUID(sid))
        session.start_time = now - timedelta(hours=3)
        session.end_time = now - timedelta(hours=1)
        await db.commit()
    assert (await client.post(virtual_url, json=body, headers=user_headers)).status_code == 409
    assert run_once.await_count == 2


async def test_team_contest_context_selftest(client, user_headers, admin_headers, monkeypatch):
    from app.models.problem import Problem
    from .conftest import create_org

    run_once = AsyncMock(return_value=SelfTestResultOut(status="accepted", output="ok", time_used_ms=1))
    monkeypatch.setattr(SelfTestService, "run_once", run_once)
    uid = (await client.get("/api/v1/users/me", headers=user_headers)).json()["data"]["id"]
    org = await create_org(client, "Context self-test", [uid])
    team = await client.post(f"/api/v1/orgs/{org}/teams", headers=user_headers, json={"name": "Training"})
    tid = team.json()["data"]["id"]
    pid = await _seed_problem("团队自测")
    created = await client.post(f"/api/v1/teams/{tid}/contests", headers=user_headers,
        json=_contest_payload(problems=[{"problem_id": pid}], start_offset=-7200, end_offset=-60))
    assert created.json()["code"] == 0, created.text
    cid = created.json()["data"]["id"]
    async with SessionLocal() as db:
        # A published global problem becoming private does not invalidate an existing contest item.
        problem = await db.get(Problem, UUID(pid))
        problem.visibility = "private"
        await db.commit()
    url = f"/api/v1/teams/{tid}/contests/{cid}/problems/{pid}/run-code"
    body = {"language": "cpp17", "code": "int main(){}", "input": ""}
    assert (await client.post(url, json=body, headers=user_headers)).json()["code"] == 0
    assert (await client.post(url, json=body, headers=admin_headers)).status_code == 403
    assert (await client.delete(f"/api/v1/teams/{tid}", headers=user_headers)).json()["code"] == 0
    assert (await client.post(url, json=body, headers=user_headers)).status_code == 403
    assert run_once.await_count == 1
