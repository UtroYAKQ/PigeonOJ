"""撤权列表、引用状态与题单历史条目的实际 API 回归。"""
from uuid import UUID, uuid4

from app.core.database import SessionLocal
from app.models.problem import Problem, ProblemTag, ProblemTagRelation
from .test_orgs import _make_org_admin, _seed_org_problem, _uid_of
from .test_team_endpoints import _create_team, _seed_problem


async def test_my_problem_list_matches_org_roles_after_revocation(client, user_headers):
    mentor, org_id = await _make_org_admin(client, "access-mentor@pigeonoj.dev")
    uid = await _uid_of(client, user_headers)
    members = f"/api/v1/orgs/{org_id}/members"
    assert (await client.post(members, json={"user_ids": [uid]}, headers=mentor)).json()["code"] == 0
    problem_id = await _seed_org_problem(
        "before revoke", org_id=org_id, owner_email="user@pigeonoj.dev",
    )
    legacy_id = await _seed_problem("own global legacy", owner_email="user@pigeonoj.dev", visibility="private")
    list_url = "/api/v1/problems"
    async def list_items(**params):
        response = await client.get(list_url, params={"scope": "mine", **params}, headers=user_headers)
        assert response.json()["code"] == 0, response.text
        return response.json()["data"]
    assert {p["id"] for p in (await list_items())["items"]} >= {problem_id, legacy_id}
    assert (await client.delete(f"{members}/{uid}", headers=mentor)).json()["code"] == 0
    assert (await client.get(f"/api/v1/problems/{problem_id}", headers=user_headers)).status_code == 403
    # 源题被其他成员修改后，原作者不得继续检索实时题名和关联标签。
    async with SessionLocal() as db:
        p = await db.get(Problem, UUID(problem_id))
        p.title = "new private metadata"
        tag = ProblemTag(name="new private tag")
        db.add(tag)
        await db.flush()
        db.add(ProblemTagRelation(problem_id=p.id, tag_id=tag.id))
        await db.commit()
    assert (await list_items(ownership="org"))["total"] == 0
    assert (await list_items(keyword="new private metadata", page_size=1))["total"] == 0
    assert (await list_items(tag="new private tag"))["total"] == 0
    assert {p["id"] for p in (await list_items(ownership="solo"))["items"]} == {legacy_id}
    assert (await client.post(members, json={"user_ids": [uid]}, headers=mentor)).json()["code"] == 0
    restored = await list_items(keyword="new private metadata")
    assert restored["total"] == 1
    assert restored["items"][0]["id"] == problem_id
    assert restored["items"][0]["tags"][0]["name"] == "new private tag"


async def test_reference_errors_hide_inaccessible_lifecycle(client):
    mentor, org_id = await _make_org_admin(client, "reference-mentor@pigeonoj.dev")
    team_id = await _create_team(client, mentor, org_id, "reference gate")
    url = f"/api/v1/teams/{team_id}/problems/references"
    missing = str(uuid4())
    private_draft = await _seed_problem("private draft", status="draft", visibility="private")
    private_published = await _seed_problem("private published", visibility="private")
    visible_draft = await _seed_org_problem(
        "visible draft", org_id=org_id, owner_email="reference-mentor@pigeonoj.dev", status="draft",
    )
    codes = []
    for pid in (missing, private_draft, private_published, visible_draft):
        response = await client.post(url, json={"problem_id": pid}, headers=mentor)
        codes.append((response.status_code, response.json()["code"], response.json()["message"]))
    assert codes[0] == codes[1] == codes[2]
    assert codes[0][:2] == (404, 3001)
    assert codes[3][:2] == (409, 3002)

    current = await _seed_problem("public source")
    assert (await client.post(url, json={"problem_id": current}, headers=mentor)).json()["code"] == 0
    async with SessionLocal() as db:
        problem = await db.get(Problem, UUID(current))
        problem.visibility = "private"
        await db.commit()
    assert (await client.post(url, json={"problem_id": current}, headers=mentor)).json()["code"] == 3003
    batch = await client.post(f"{url}/batch", json={
        "problem_ids": [missing, private_draft, private_published, current],
    }, headers=mentor)
    failed = batch.json()["data"]["failed"]
    assert [item["code"] for item in failed] == [3001, 3001, 3001, 3003]
    assert failed[0]["message"] == failed[1]["message"] == failed[2]["message"]


async def test_archived_problem_set_items_preserve_history_and_open_permission(client, admin_headers, user_headers):
    pid = await _seed_problem("archive item")
    current = await _seed_problem("current public item")
    root = "/api/v1/problem-sets"
    created = await client.post(root, json={"title": "history set", "visibility": "public"}, headers=admin_headers)
    sid = created.json()["data"]["id"]
    url = f"{root}/{sid}"
    items = [{"problem_id": pid, "sort_order": 0}, {"problem_id": current, "sort_order": 1}]
    assert (await client.put(f"{url}/items", json={"items": items}, headers=admin_headers)).json()["code"] == 0
    mentor, org_id = await _make_org_admin(client, "set-mentor@pigeonoj.dev")
    team_id = await _create_team(client, mentor, org_id, "history team")
    team_root = f"/api/v1/teams/{team_id}/problem-sets"
    created = await client.post(team_root, json={"title": "history team set"}, headers=mentor)
    team_url = f"{team_root}/{created.json()['data']['id']}"
    assert (await client.put(f"{team_url}/items", json={"items": items}, headers=mentor)).json()["code"] == 0

    assert (await client.post(f"/api/v1/problems/{pid}/archive", headers=admin_headers)).json()["code"] == 0
    for path, headers, can_open in (
        (url, user_headers, False), (url, admin_headers, True), (team_url, mentor, False),
    ):
        detail = (await client.get(path, headers=headers)).json()["data"]
        assert detail["item_ids"] == [pid, current]
        assert detail["items_total"] == 2
        assert detail["items"][0]["title"] == "archive item"
        assert detail["items"][0]["unavailable"] is True
        assert detail["items"][0]["can_open"] is can_open
        assert detail["items"][1]["unavailable"] is False
        assert detail["items"][1]["can_open"] is True
        response = await client.get(f"{path}/problems/{pid}", headers=headers)
        assert (response.status_code == 200) is can_open
