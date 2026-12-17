"""Admin report through real routes, including complete CSV independent of pagination."""
import csv
import io
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from app.core.database import SessionLocal
from app.models.judge import Submission
from app.models.team import Homework, HomeworkMember, HomeworkProblem, TeamMember
from app.models.user import User
from app.services.admin.homework import _csv_label
from .test_team_problem_set_board import (
    _approve_all, _create_team, _org_admin_headers, _seed_problem, _user_headers,
)

ROOT = "/api/v1/admin/homeworks"


def test_csv_name_remains_text():
    for name in ("   +1", "\tSUM", "  ＝1", "＠mention", "-1", "\r=1", "\n＋1"):
        assert _csv_label(name) == "'" + name
    assert _csv_label('阿宁,"小云"') == '阿宁,"小云"'


async def test_admin_homework_report(client, admin_headers):
    teacher, org = await _org_admin_headers(client, "coach-report@pigeonoj.dev", "报表教练")
    tid = await _create_team(client, teacher, org, "统计训练组")
    team_url = f"/api/v1/teams/{tid}"
    people = {}
    for key, name in (("partial", "部分通过"), ("zero", "无提交"), ("left", "退队学员"),
                      ("new", "新成员")):
        headers = await _user_headers(client, f"{key}-report@pigeonoj.dev", name)
        people[key] = (UUID((await client.get("/api/v1/users/me", headers=headers)).json()["data"]["id"]), headers)
        if key != "new":
            await client.post(team_url + "/applications", json={}, headers=headers)
    await _approve_all(client, tid, teacher)
    a, b, other = [await _seed_problem(n) for n in ("快照题甲", "快照题乙", "无关题")]
    set_id = (await client.post(team_url + "/problem-sets", json={"title": "统计题单"},
                                headers=teacher)).json()["data"]["id"]
    await client.put(team_url + f"/problem-sets/{set_id}/items", headers=teacher,
                     json={"items": [{"problem_id": a, "sort_order": 0}, {"problem_id": b, "sort_order": 1}]})
    now = datetime.now(timezone.utc)
    payload = {"set_id": set_id, "title": "训练%一", "instructions": "第一版",
               "due_at": (now + timedelta(days=1)).isoformat(), "allow_late": True}
    async def create(data):
        result = await client.post(team_url + "/homeworks", headers=teacher, json=data)
        assert result.json()["code"] == 0, result.text
        return UUID(result.json()["data"]["id"])
    hid = await create(payload)
    upcoming = await create({**payload, "title": "第二次", "starts_at": (now + timedelta(hours=1)).isoformat()})
    await client.post(team_url + "/applications", json={}, headers=people["new"][1])
    await _approve_all(client, tid, teacher)
    teacher_id = UUID((await client.get("/api/v1/users/me", headers=teacher)).json()["data"]["id"])
    async with SessionLocal() as db:
        task = await db.get(Homework, hid)
        task.starts_at, task.due_at = now - timedelta(days=2), now - timedelta(days=1)
        (await db.get(User, people["partial"][0])).nickname = '=1+1,"示例"'
        await db.execute(TeamMember.__table__.update().where(
            TeamMember.team_id == UUID(tid), TeamMember.user_id == people["left"][0]).values(status="exited"))
        for uid, pid, s, task_id, late in [
            (teacher_id, a, "accepted", hid, False), (teacher_id, a, "accepted", hid, False),
            (teacher_id, b, "accepted", hid, True),
            (people["partial"][0], a, "accepted", hid, False),
            (people["partial"][0], b, "wrong_answer", hid, False),
            (people["partial"][0], b, "accepted", upcoming, False),
            (people["partial"][0], other, "accepted", hid, False),
            (people["left"][0], a, "accepted", hid, False),
            (people["new"][0], a, "accepted", hid, False),
        ]:
            db.add(Submission(user_id=uid, problem_id=UUID(pid), status=s, language="cpp17",
                              code="private_source_sentinel", submit_type="homework", homework_id=task_id,
                              is_late=late, context_type="team", context_team_id=UUID(tid),
                              context_org_id=UUID(org)))
        await db.commit()
    url = f"{ROOT}/{hid}"
    for endpoint in (ROOT, url, url + "/progress", url + "/progress.csv"):
        assert (await client.get(endpoint)).status_code == 401
        for non_admin in (teacher, people["partial"][1]):
            assert (await client.get(endpoint, headers=non_admin)).status_code == 403
    async def get(path, **params):
        resp = await client.get(path, params=params, headers=admin_headers)
        assert resp.status_code == 200, resp.text
        return resp.json()["data"]
    assert (await get(ROOT, team_id=tid, keyword="统计训练组"))["total"] == 2
    assert (await get(ROOT, team_id=str(uuid4())))["total"] == 0
    assert (await get(ROOT, keyword="%", status="ended"))["total"] == 1
    assert (await get(ROOT, status="upcoming"))["items"][0]["id"] == str(upcoming)
    assert (await get(ROOT, status="active"))["total"] == 0
    listing = (await get(ROOT, keyword="训练%", status="ended"))["items"][0]
    assert (listing["assigned_count"], listing["submitted_count"], listing["completed_count"],
            listing["problem_count"]) == (3, 2, 1, 2)
    assert (await get(url)) == {**listing, "instructions": "第一版"}
    page = await get(url + "/progress", page_size=1)
    assert page["total"] == 3 and len(page["items"]) == 1
    students = {r["user_id"]: r for r in (await get(url + "/progress"))["items"]}
    assert students[str(teacher_id)]["late"] and students[str(teacher_id)]["solved_problems"] == 2
    partial = students[str(people["partial"][0])]
    assert (partial["submitted_problems"], partial["solved_problems"], partial["submission_count"]) == (2, 1, 2)
    zero = students[str(people["zero"][0])]
    assert zero["last_submitted_at"] is None and zero["submission_count"] == 0
    blob = await client.get(url + "/progress.csv", headers=admin_headers)
    assert "no-store" in blob.headers["cache-control"]
    assert blob.headers["content-type"].startswith("text/csv")
    assert blob.content.startswith(b"\xef\xbb\xbf") and b"private_source_sentinel" not in blob.content
    rows = list(csv.DictReader(io.StringIO(blob.content.decode("utf-8-sig"))))
    assert len(rows) == 3 and {r["完成情况"] for r in rows} == {"已完成", "已提交未完成", "未提交"}
    assert any(r["昵称"] == '\'=1+1,"示例"' for r in rows)
    assert "No" in (await client.get(url + "/progress.csv?lang=en", headers=admin_headers)).text
    # An empty legacy snapshot is not a vacuous completion. Empty rosters export headers only.
    async with SessionLocal() as db:
        await db.execute(HomeworkProblem.__table__.delete().where(HomeworkProblem.homework_id == upcoming))
        await db.commit()
    blank = await get(f"{ROOT}/{upcoming}")
    assert (blank["problem_count"], blank["assigned_count"], blank["completed_count"]) == (0, 3, 0)
    async with SessionLocal() as db:
        await db.execute(HomeworkMember.__table__.delete().where(HomeworkMember.homework_id == upcoming))
        await db.commit()
    assert (await get(f"{ROOT}/{upcoming}"))["assigned_count"] == 0
    assert (await get(f"{ROOT}/{upcoming}/progress"))["total"] == 0
    empty = await client.get(f"{ROOT}/{upcoming}/progress.csv", headers=admin_headers)
    assert len(list(csv.reader(io.StringIO(empty.content.decode("utf-8-sig"))))) == 1
    for path in ("", "/progress", "/progress.csv"):
        assert (await client.get(f"{ROOT}/{uuid4()}{path}", headers=admin_headers)).status_code == 404
