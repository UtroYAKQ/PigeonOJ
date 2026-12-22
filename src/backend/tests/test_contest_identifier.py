"""Registration identifiers: actual public/team routes and contest-local standings."""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.redis import get_redis
from app.models.contest import Contest, ContestBoardSnapshot, ContestRanking
from app.models.user import User
from app.services.contest.board import _board_cache_key

from .test_contests import _contest_payload, _seed_problem
from .test_teams import _org_admin_headers, _create_team


async def test_formal_identifier_lifecycle(client, admin_headers, user_headers):
    pid = await _seed_problem("测试题")
    payload = _contest_payload(problems=[{"problem_id": pid}], start_offset=7200,
                               end_offset=10800, reg_end_offset=3600)
    root = "/api/v1/contests"
    async def contest(**kwargs):
        response = await client.post(root, json=payload | kwargs, headers=admin_headers)
        assert response.status_code == 200, response.text
        return f"{root}/{response.json()['data']['id']}"

    plain = await contest()
    label = {"participant_identifier": "软开二班王小明"}
    assert (await client.post(plain + "/register", json=label, headers=user_headers)).status_code == 400
    assert (await client.post(plain + "/register", headers=user_headers)).status_code == 200
    assert (await client.post(plain + "/register", json={}, headers=admin_headers)).status_code == 200
    path = await contest(identifier_prompt="班级＋姓名")
    cid = UUID(path.rsplit("/", 1)[1])
    edit = path + "/registration/identifier"
    assert (await client.post(path + "/register", headers=user_headers)).status_code == 400
    for bad in (" ", "a"*65, "a\nb"):
        assert (await client.post(path + "/register", json={"participant_identifier": bad}, headers=user_headers)).status_code >= 400
    assert (await client.post(path + "/register", json=label, headers=user_headers)).status_code == 200
    assert (await client.put(edit, json=label, headers=admin_headers)).status_code == 409
    assert (await client.put(path, json={"identifier_prompt": None}, headers=admin_headers)).status_code == 409
    assert (await client.put(edit, json={"participant_identifier": "  软开三班王小明 "}, headers=user_headers)).status_code == 200
    assert (await client.get(path, headers=user_headers)).json()["data"]["my_participant_identifier"] == "软开三班王小明"
    assert (await client.get(path, headers=admin_headers)).json()["data"]["my_participant_identifier"] is None
    assert (await client.get(plain, headers=user_headers)).json()["data"]["my_participant_identifier"] is None
    roster = await client.get(f"/api/v1/admin/contests/{cid}/registrations", params={"keyword":"三班"}, headers=admin_headers)
    assert [r["participant_identifier"] for r in roster.json()["data"]["items"]] == ["软开三班王小明"]
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        uid = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        c = await db.get(Contest, cid)
        c.register_end_time = now - timedelta(minutes=10)
        db.add(ContestRanking(contest_id=cid, user_id=uid, problem_id=UUID(pid), attempts=1))
        await db.commit()
    assert (await client.put(edit, json=label, headers=user_headers)).status_code == 200
    # Read twice (miss/hit). Scores are shared; labels aren't serialized to Redis.
    for _ in range(2):
        board = (await client.get(path + "/board", headers=user_headers)).json()["data"]
        assert board["rows"][0]["nickname"] == "普通用户"
        assert board["rows"][0]["participant_identifier"] == board["me"]["participant_identifier"] == "软开二班王小明"
    assert "软开二班" not in (await get_redis().get(_board_cache_key(cid)))
    async with SessionLocal() as db:
        c = await db.get(Contest, cid)
        c.start_time = now - timedelta(minutes=5)
        c.board_frozen = True
        # An old snapshot lacking both nickname and identifier must still gain its label.
        snapshot = dict(board["rows"][0], nickname="", total_penalty=45)
        del snapshot["participant_identifier"]
        db.add(ContestBoardSnapshot(contest_id=cid, frozen_at=now, rows=[snapshot]))
        await db.commit()
    assert (await client.put(edit, json={"participant_identifier":"太晚了"}, headers=user_headers)).status_code == 409
    frozen = (await client.get(path + "/board", headers=user_headers)).json()["data"]
    assert frozen["me"]["participant_identifier"] == "软开二班王小明"
    assert frozen["me"]["total_penalty"] == 45
    actual = (await client.get(path + "/board?reveal=true", headers=admin_headers)).json()["data"]
    assert actual["rows"][0]["participant_identifier"] == "软开二班王小明"
    assert actual["rows"][0]["total_penalty"] == 0


async def test_team_identifier_scope(client, user_headers):
    mentor, oid = await _org_admin_headers(client)
    team = (await _create_team(client, mentor, oid, {"name":"校内测试队"}))["id"]
    other = (await _create_team(client, mentor, oid, {"name":"另一队"}))["id"]
    root = f"/api/v1/teams/{team}/contests"
    payload = _contest_payload(problems=[], start_offset=1800, reg_end_offset=1500)
    response = await client.post(root, json=payload | {"identifier_prompt":"班级与姓名"}, headers=mentor)
    assert response.status_code == 200, response.text
    cid = response.json()["data"]["id"]
    path = f"{root}/{cid}"
    label = {"participant_identifier":"校队测试成员"}
    assert (await client.post(path + "/register", json=label, headers=mentor)).status_code == 200
    assert (await client.put(path + "/registration/identifier", json=label, headers=mentor)).status_code == 200
    roster = await client.get(path + "/registrations", params={"keyword":"校队"}, headers=mentor)
    assert roster.json()["data"]["items"][0]["participant_identifier"] == "校队测试成员"
    assert (await client.get(path + "/registrations", headers=user_headers)).status_code == 403
    assert (await client.get(f"/api/v1/teams/{other}/contests/{cid}/registrations", headers=mentor)).status_code == 404
    assert (await client.put(f"/api/v1/contests/{cid}/registration/identifier", json=label, headers=user_headers)).status_code == 403
