from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.core.database import SessionLocal
from app.models.judge import Submission
from app.models.team import Homework
from .test_team_endpoints import _seed_org_problem
from .test_org_problem_set import _create_org_set, _put_items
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
    source = await _create_org_set(client, owner, org, "训练题单")
    assert (await _put_items(client, owner, org, source, [pid]))["code"] == 0
    root += "/homeworks"
    now = datetime.now(timezone.utc)
    body = {"title": "第一次作业", "org_set_id": source, "due_at": (now + timedelta(days=1)).isoformat()}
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
    assert (await _put_items(client, owner, org, source, []))["code"] == 0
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
        assert sub.problem_title_snapshot == "训练题"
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
    assert len(manager_view["members"]) == 1
    assert manager_view["member_count"] == 2 and detail["member_count"] is None
    assert manager_view["can_manage"]
    other_id = manager_view["members"][0]["user_id"]
    roster = url + "/members"
    assert (await client.get(roster, headers=member)).json()["code"] == 2003
    pages = [(await client.get(roster, params={"page": n, "page_size": 1}, headers=owner))
             .json()["data"] for n in (1, 2, 3)]
    assert [p["total"] for p in pages] == [2, 2, 2]
    assert [len(p["items"]) for p in pages] == [1, 1, 0]
    assert {p["items"][0]["user_id"] for p in pages[:2]} == {uid, other_id}
    assert [p["items"][0]["rank"] for p in pages[:2]] == [1, 2]
    assert pages[0]["items"][0]["user_id"] == uid
    coach = (await client.get(roster, params={"keyword": "教练"}, headers=owner)).json()["data"]
    assert coach["items"][0]["rank"] == 2
    tied = (await client.get(later + "/members", headers=owner)).json()["data"]
    assert [m["rank"] for m in tied["items"]] == [1, 1]
    filtered = (await client.get(roster, params={"keyword": "学生"}, headers=owner)).json()["data"]
    assert filtered["total"] == 1 and filtered["items"][0]["scores"] == {pid: 100}
    assert (await client.get(roster, params={"keyword": "%"}, headers=owner)).json()["data"]["total"] == 0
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
    team_root = f"/api/v1/teams/{team}"
    assert (await client.get(team_root + "/problem-sets", headers=owner)).json()["data"]["total"] == 0
    assert (await client.put(team_root + "/members/" + uid + "/admin", headers=owner,
                             json={"is_admin": True})).json()["code"] == 0
    assert (await client.post(root, headers=member, json=body)).json()["code"] == 2003
    assert (await client.put(team_root + "/members/" + uid + "/admin", headers=owner,
                             json={"is_admin": False})).json()["code"] == 0
    assert (await client.delete(team_root + "/members/" + uid, headers=owner)).json()["code"] == 0
    assert (await client.get(roster, headers=owner)).json()["data"]["total"] == 1


async def test_homework_sources(client):
    owner, org = await _org_admin_headers(client, "sources-hw@pigeonoj.dev", "组题教练")
    team = await _create_team(client, owner, org, "自主组题")
    root = f"/api/v1/teams/{team}"
    tasks = root + "/homeworks"
    ids = [await _seed_problem(title) for title in ("第二题", "第一题")]
    body = {"title": "自主组题", "due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    result = await client.post(tasks, headers=owner, json={**body, "problem_ids": ids})
    assert result.json()["code"] == 0, result.text
    created = result.json()["data"]
    assert created["set_id"] is None
    detail = (await client.get(tasks + "/" + created["id"], headers=owner)).json()["data"]
    assert [p["id"] for p in detail["problems"]] == ids
    assert (await client.get(root + "/problem-sets", headers=owner)).json()["data"]["total"] == 0
    local = (await client.post(root + "/problem-sets", headers=owner,
                               json={"title": "团队题单"})).json()["data"]["id"]
    other, other_org = await _org_admin_headers(client, "org-hw@pigeonoj.dev", "外部教练")
    foreign = await _create_org_set(client, other, other_org, "其他组织")
    assert (await _put_items(client, other, other_org, foreign, ids))["code"] == 0
    empty = await _create_org_set(client, owner, org, "空题单")
    for source in ({}, {"problem_ids": []}, {"problem_ids": ids * 2}, {"problem_ids": [team]},
                   {"set_id": local}, {"org_set_id": local}, {"org_set_id": foreign},
                   {"org_set_id": empty}, {"org_set_id": empty, "problem_ids": ids}):
        assert (await client.post(tasks, headers=owner, json={**body, **source})).json()["code"] != 0
    assert (await client.get(tasks, headers=owner)).json()["data"]["total"] == 1


async def test_admin_team_homework_list(client, admin_headers):
    """后台团队作业列表：admin 免成员门，附题目数 / 在册成员数与关键字过滤。"""
    owner, org = await _org_admin_headers(client, "owner-hw-admin@pigeonoj.dev", "后台作业教练")
    team = await _create_team(client, owner, org, "后台作业训练")
    member = await _user_headers(client, "student-hw-admin@pigeonoj.dev", "后台作业学生")
    root = f"/api/v1/teams/{team}"
    await client.post(root + "/applications", json={}, headers=member)
    await _approve_all(client, team, owner)
    pid = await _seed_problem("后台作业训练题")
    now = datetime.now(timezone.utc)
    body = {"title": "后台作业 A", "problem_ids": [pid],
            "due_at": (now + timedelta(days=1)).isoformat()}
    created = await client.post(root + "/homeworks", json=body, headers=owner)
    assert created.json()["code"] == 0, created.text
    hid = created.json()["data"]["id"]
    await client.post(root + "/homeworks", json={**body, "title": "后台作业 B"}, headers=owner)

    admin_root = f"/api/v1/admin/teams/{team}/homeworks"
    result = await client.get(admin_root, headers=admin_headers)
    assert result.json()["code"] == 0
    data = result.json()["data"]
    assert data["total"] == 2
    row = next(item for item in data["items"] if item["id"] == hid)
    assert row["problem_count"] == 1
    assert row["member_count"] == 2
    assert (await client.get(admin_root, params={"keyword": "作业 A"},
                             headers=admin_headers)).json()["data"]["total"] == 1
    assert (await client.get(admin_root, params={"keyword": "不存在"},
                             headers=admin_headers)).json()["data"]["total"] == 0
    detail = await client.get(f"/api/v1/admin/teams/{team}", headers=admin_headers)
    assert detail.json()["data"]["homework_count"] == 2
    assert (await client.get(admin_root, headers=member)).json()["code"] != 0


async def test_admin_homeworks(client, admin_headers):
    owner, org = await _org_admin_headers(client, "coach-admin-hw@pigeonoj.dev", "全站作业教练")
    team = await _create_team(client, owner, org, "周末集训")
    problem = await _seed_problem("作业题目")
    publish = f"/api/v1/teams/{team}/homeworks"
    now = datetime.now(timezone.utc)
    start = now + timedelta(hours=1)
    due = now + timedelta(days=1)
    base = {"title": "练习%一", "instructions": "按顺序练习", "problem_ids": [problem],
            "due_at": due.isoformat()}
    created = await client.post(publish, headers=owner, json=base)
    hid = created.json()["data"]["id"]
    later = await client.post(publish, headers=owner, json={
        **base, "title": "练习二", "starts_at": start.isoformat(), "allow_late": True,
    })
    other = later.json()["data"]["id"]
    root = "/api/v1/admin/homeworks"
    detail = f"{root}/{hid}"
    future = f"{root}/{other}"
    for path in (root, detail, detail + "/members"):
        assert (await client.get(path, headers=owner)).json()["code"] == 2003
    assert (await client.patch(detail, headers=owner, json={"allow_late": True})).json()["code"] == 2003
    for keyword in ("周末集训", "全站作业教练", "coach-admin-hw", "练习%"):
        result = await client.get(root, headers=admin_headers, params={
            "keyword": keyword, "status": "running", "allow_late": False,
        })
        assert result.json()["code"] == 0, result.text
        page = result.json()["data"]
        assert page["total"] == 1 and page["items"][0]["id"] == hid
        assert page["items"][0]["problem_count"] == page["items"][0]["member_count"] == 1
        assert "instructions" not in page["items"][0]
    page = (await client.get(root, headers=admin_headers, params={
        "keyword": "周末集训", "page_size": 1, "page": 2,
    })).json()["data"]
    assert page["total"] == 2 and page["items"][0]["id"] == hid
    task = (await client.get(future, headers=admin_headers)).json()["data"]
    assert task["team_id"] == team and task["problems"][0]["id"] == problem
    assert task["instructions"] == "按顺序练习"
    ranks = (await client.get(detail + "/members", headers=admin_headers)).json()["data"]
    assert ranks["total"] == 1 and ranks["items"][0]["rank"] == 1
    assert (await client.get(publish + "/" + hid, headers=admin_headers)).json()["code"] != 0
    for body in ({}, {"allow_late": None}, {"problem_ids": []}, {"starts_at": start.isoformat()},
                 {"due_at": now.isoformat()}, {"title": "禁止改名"}):
        assert (await client.patch(detail, headers=admin_headers, json=body)).json()["code"] != 0
    assert (await client.patch(future, headers=admin_headers,
                               json={"starts_at": due.isoformat()})).json()["code"] == 3002
    changes = {"starts_at": (start + timedelta(hours=2)).isoformat(),
               "due_at": (due + timedelta(hours=2)).isoformat(), "allow_late": False, "show_editorial": True}
    assert (await client.patch(future, headers=admin_headers, json=changes)).json()["code"] == 0
    updated = (await client.get(publish + "/" + other, headers=owner)).json()["data"]
    assert updated["show_editorial"] and not updated["allow_late"]
    for key in ("starts_at", "due_at"):
        assert datetime.fromisoformat(updated[key]) == datetime.fromisoformat(changes[key])
    assert updated["problems"][0]["id"] == problem
    assert (await client.post(f"/api/v1/admin/teams/{team}/disband", headers=admin_headers)).json()["code"] == 0
    assert (await client.patch(detail, headers=admin_headers, json={"allow_late": True})).json()["code"] == 3002
    assert (await client.get(detail, headers=admin_headers)).json()["data"]["team_status"] == "disbanded"


async def test_homework_template_direct_org_problem_does_not_grant_team_wide_access(client):
    email = "template-hw@pigeonoj.dev"
    owner, org = await _org_admin_headers(client, email, "教练")
    team = await _create_team(client, owner, org, "练习")
    root = f"/api/v1/teams/{team}"
    pid = await _seed_org_problem("组织题", org_id=org, owner_email=email)
    source = await _create_org_set(client, owner, org, "预设")
    assert (await _put_items(client, owner, org, source, [pid]))["code"] == 0
    body = {"title": "作业", "org_set_id": source,
            "due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    tasks = root + "/homeworks"
    result = await client.post(tasks, headers=owner, json=body)
    assert result.json()["code"] == 0, result.text
    assert (await client.get(tasks, headers=owner)).json()["data"]["total"] == 1
    item = tasks + "/" + result.json()["data"]["id"] + "/problems/" + pid
    assert (await client.get(item, headers=owner)).json()["code"] == 0
    assert (await client.get(root + "/problems/" + pid, headers=owner)).json()["code"] == 3001
