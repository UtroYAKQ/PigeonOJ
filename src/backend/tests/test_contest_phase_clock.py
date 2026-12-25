"""服务器阶段由时间窗决定，不等待状态机巡检。"""
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.contest import Contest, ContestRegistration
from app.models.judge import Submission
from app.models.user import User

from .test_contests import _contest_payload, _seed_problem


async def test_contest_authoritative_phase(client, admin_headers, user_headers, monkeypatch):
    pid = await _seed_problem("阶段检查")
    response = await client.post("/api/v1/contests", headers=admin_headers,
        json=_contest_payload(problems=[{"problem_id": pid}], start_offset=3600, end_offset=7200,
                             reg_start_offset=-7200, reg_end_offset=-60))
    cid = response.json()["data"]["id"]
    async with SessionLocal() as db:
        contest = await db.get(Contest, UUID(cid))
        start, end = contest.start_time, contest.end_time
        uid = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        db.add(ContestRegistration(contest_id=UUID(cid), user_id=uid))
        # The lifecycle has not yet advanced the persisted status.
        assert contest.status == "scheduled"
        await db.commit()

    clock = SimpleNamespace(now=start - timedelta(microseconds=1))
    monkeypatch.setattr("app.services.contest.base._now", lambda: clock.now)
    monkeypatch.setattr("app.services.contest.queries._now", lambda: clock.now)
    monkeypatch.setattr("app.services.contest.management._now", lambda: clock.now)
    monkeypatch.setattr("app.services.contest.virtual.utcnow", lambda: clock.now)
    root = f"/api/v1/contests/{cid}"
    problem = f"{root}/problems/{pid}"

    async def phase(expected):
        detail = (await client.get(root, headers=user_headers)).json()["data"]
        assert detail["status"] == expected
        assert datetime.fromisoformat(detail["server_now"].replace("Z", "+00:00")) == clock.now
        listed = (await client.get("/api/v1/contests", params={"status": expected})).json()["data"]
        assert cid in [row["id"] for row in listed["items"]]
        return detail

    assert not (await phase("scheduled"))["can_view_problems"]
    assert (await client.get(problem, headers=user_headers)).status_code == 403
    assert (await client.put(root, headers=admin_headers, json={"title": "赛前改名"})).status_code == 200
    clock.now = start
    # 尚未巡检，管理员保存之前打开的表单也不能再改题、改名或推迟开赛。
    running = await phase("running")
    assert running["can_submit"]
    for data in ({"problems": []}, {"title": "赛中改名"}):
        assert (await client.put(root, headers=admin_headers, json=data)).status_code == 409
    assert (await client.post(root + "/delay-start", headers=admin_headers, json={"minutes": 15})).status_code == 409
    unchanged = await phase("running")
    assert unchanged["title"] == "赛前改名" and [p["problem_id"] for p in unchanged["problems"]] == [pid]

    data = (await client.get(problem, headers=user_headers)).json()["data"]
    assert data["tags"] == [] and not data["can_view_editorial"]
    body = {"language": "cpp17", "code": "int main(){}"}
    clock.now = end
    assert (await phase("finished"))["can_submit"]
    result = await client.post(problem + "/submissions", headers=user_headers, json=body)
    assert result.json()["code"] == 0, result.text
    async with SessionLocal() as db:
        row = await db.get(Submission, UUID(result.json()["data"]["submission_id"]))
        assert row.contest_phase == "post" and row.created_at == end
        contest = await db.get(Contest, UUID(cid))
        assert contest.status == "scheduled"
        contest.status = "finished"
        await db.commit()
    # Even if the persisted status says finished, a running request must not expose editorial.
    clock.now = start + timedelta(seconds=1)
    data = (await client.get(problem, headers=user_headers)).json()["data"]
    assert not data["can_view_editorial"]
