from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.core.database import SessionLocal
from app.models.judge import Submission
from app.models.team import Homework
from .test_team_problem_set_board import (
    _approve_all, _create_team, _org_admin_headers, _seed_problem, _user_headers,
)


async def test_team_homework(client):
    owner, org = await _org_admin_headers(client, "owner-hw@pigeonoj.dev", "作业教练")
    team = await _create_team(client, owner, org, "训练")
    member = await _user_headers(client, "student-hw@pigeonoj.dev", "作业学生")
    outsider = await _user_headers(client, "other-hw@pigeonoj.dev", "其他学生")
    root = f"/api/v1/teams/{team}"
    await client.post(root + "/applications", json={}, headers=member)
    await _approve_all(client, team, owner)
    pid = await _seed_problem("训练题")
    sets = root + "/problem-sets"
    result = await client.post(sets, json={"title": "训练题单"}, headers=owner)
    source = result.json()["data"]["id"]
    items = sets + "/" + source + "/items"
    await client.put(items, json={"items": [{"problem_id": pid, "sort_order": 0}]}, headers=owner)
    root += "/homeworks"
    now = datetime.now(timezone.utc)
    body = {"title": "第一次作业", "set_id": source, "due_at": (now + timedelta(days=1)).isoformat()}
    assert (await client.post(root, json=body, headers=member)).json()["code"] == 2003
    result = await client.post(root, json=body, headers=owner)
    assert result.json()["code"] == 0, result.text
    hid = result.json()["data"]["id"]
    url = root + "/" + hid
    assert (await client.get(root, headers=member)).json()["data"]["total"] == 1
    assert (await client.get(root, params={"keyword": "第一次"}, headers=member)).json()["data"]["total"] == 1
    assert (await client.get(root, params={"keyword": "不存在"}, headers=member)).json()["data"]["total"] == 0
    assert (await client.get(url, headers=outsider)).json()["code"] == 2003
    future = await client.post(root, json={
        **body, "starts_at": (now + timedelta(hours=1)).isoformat(),
    }, headers=owner)
    later = root + "/" + future.json()["data"]["id"]
    assert not (await client.get(later, headers=member)).json()["data"]["problems"]
    assert (await client.get(later + "/problems/" + pid, headers=member)).json()["code"] == 3001
    await client.delete(items + "/" + pid, headers=owner)
    detail = (await client.get(url, headers=member)).json()["data"]
    assert len(detail["members"]) == 1 and detail["problems"][0]["id"] == pid
    assert detail["submissions_scope"] == "own"
    assert datetime.fromisoformat(detail["server_now"]).tzinfo is not None
    assert (await client.get(url, headers=owner)).json()["data"]["submissions_scope"] == "all"
    uid = detail["members"][0]["user_id"]
    target = url + "/members/" + uid
    problem = url + "/problems/" + pid
    assert not (await client.get(problem, headers=member)).json()["data"]["can_view_editorial"]
    data = {"language": "cpp17", "code": "int main(){}"}
    result = await client.post(problem + "/submissions", json=data, headers=member)
    assert result.json()["code"] == 0, result.text
    sid = result.json()["data"]["submission_id"]
    owner_result = await client.post(problem + "/submissions", json=data, headers=owner)
    assert owner_result.json()["code"] == 0, owner_result.text
    owner_sid = owner_result.json()["data"]["submission_id"]
    assert (await client.get(url + "/submissions", headers=member)).json()["code"] == 2003
    assert (await client.get(url + "/submissions/" + owner_sid, headers=member)).json()["code"] == 3001
    assert (await client.get(url + "/submissions/" + sid, headers=member)).json()["code"] == 0
    async with SessionLocal() as db:
        sub = await db.get(Submission, UUID(sid))
        assert sub.submit_type == "homework" and str(sub.context_team_id) == team
        assert not sub.is_late and sub.contest_phase is None
        sub.score, sub.status = 100, "accepted"
        hw = await db.get(Homework, UUID(hid))
        hw.starts_at = now - timedelta(hours=2)
        hw.due_at = now - timedelta(hours=1)
        await db.commit()
    assert (await client.post(problem + "/submissions", json=data, headers=member)).json()["code"] == 3002
    assert (await client.get(url, headers=member)).json()["data"]["submissions_scope"] == "all"
    after_due = await client.get(url + "/submissions", headers=member)
    assert after_due.json()["data"]["total"] == 2
    owner_detail = await client.get(url + "/submissions/" + owner_sid, headers=member)
    assert owner_detail.json()["data"]["code"] == data["code"]
    assert (await client.get(target + "/submissions", headers=owner)).json()["data"]["total"] == 1
    result = await client.get(url + "/submissions/" + sid, headers=owner)
    assert result.json()["data"]["code"] == data["code"]
    assert (await client.get(later + "/submissions/" + sid, headers=owner)).json()["code"] == 3001
    manager_view = (await client.get(url, headers=owner)).json()["data"]
    assert len(manager_view["members"]) == 2
    assert manager_view["can_manage"]
    other_id = next(m["user_id"] for m in manager_view["members"] if m["user_id"] != uid)
    other_attempts = await client.get(url + "/members/" + other_id + "/submissions", headers=member)
    assert other_attempts.json()["code"] == 2003
    all_rows = await client.get(url + "/submissions", headers=owner)
    assert all_rows.json()["data"]["total"] == 2
    assert {item["nickname"] for item in all_rows.json()["data"]["items"]} == {
        "作业学生", "作业教练",
    }
    assert (await client.get(url + "/submissions", headers=member)).json()["code"] == 0
    assert (await client.get(url + "/submissions", params={"keyword": "学生"},
                             headers=owner)).json()["data"]["total"] == 1
    assert (await client.get(url + "/submissions", params={"keyword": "教练"},
                             headers=owner)).json()["data"]["total"] == 1
    assert (await client.get(url + "/submissions", params={"keyword": "不存在"},
                             headers=owner)).json()["data"]["total"] == 0
    assert (await client.get(url + "/submissions", params={"status": "accepted"},
                             headers=owner)).json()["data"]["total"] == 1
    accepted = await client.get(target + "/submissions", params={"status": "accepted"}, headers=member)
    assert accepted.json()["data"]["total"] == 1
    assert accepted.json()["data"]["items"][0]["nickname"] == "作业学生"
    assert "time_used_ms" in accepted.json()["data"]["items"][0]
    assert (await client.get(target + "/submissions", params={"language": "python3.12"},
                             headers=member)).json()["data"]["total"] == 0
    row = (await client.get(url, headers=member)).json()["data"]["members"][0]
    assert row["solved"] == [pid] and "feedback" not in row
    async with SessionLocal() as db:
        hw = await db.get(Homework, UUID(hid))
        hw.allow_late = True
        await db.commit()
    result = await client.post(problem + "/submissions", json=data, headers=member)
    assert result.json()["code"] == 0, result.text
    row = (await client.get(url, headers=member)).json()["data"]["members"][0]
    assert row["late"] and row["scores"][pid] == 100
