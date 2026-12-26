"""Private cloud drafts: real API/database/context isolation and competing writes."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models.code_draft import UserCodeDraft
from app.models.contest import Contest, ContestProblem, ContestRegistration
from app.models.problem import Problem, UserProblemBookmark
from app.models.user import User

URL = "/api/v1/users/me/code-drafts"
ADMIN = "admin@pigeonoj.dev"
USER = "user@pigeonoj.dev"


async def seed_problem(*, visibility="public", status="published", owner=ADMIN, scope="default"):
    async with SessionLocal.begin() as db:
        uid = await db.scalar(select(User.id).where(User.email == owner))
        p = Problem(
            title="Draft fixture",
            description="D",
            owner_id=uid,
            status=status,
            visibility=visibility,
            allowed_languages=scope,
            verified_at=datetime.now(UTC) if status == "published" else None,
        )
        db.add(p)
        await db.flush()
        return p.id


def path(pid, language="cpp17", **params):
    return f"{URL}/{pid}/{language}?" + "&".join(f"{k}={v}" for k, v in (params or {"context": "problems"}).items())


async def save(client, headers, url, code):
    return await client.put(url, headers=headers, json={"code": code})


async def test_drafts_are_private_shared_only_by_owner_and_stable_same_content(client, admin_headers, user_headers):
    pid = await seed_problem()
    url = path(pid)
    assert (await client.get(url)).status_code == 401
    response = await client.get(url, headers=user_headers)
    assert response.json()["data"] is None
    assert response.headers["cache-control"] == "private, no-store"
    first = await save(client, user_headers, url, "中文\n// code")
    assert first.status_code == 200, first.text
    assert first.headers["cache-control"] == "private, no-store"
    first_data = first.json()["data"]
    assert first_data["code"] == "中文\n// code"
    assert (await save(client, user_headers, url, first_data["code"])).json()["data"] == first_data
    legacy = await save(client, {**user_headers, "X-Draft-If-Absent": "true"}, url, "stale browser draft")
    assert legacy.json()["data"] == first_data
    assert (await client.get(url, headers=admin_headers)).json()["data"] is None
    assert (await save(client, admin_headers, url, "admin own")).status_code == 200
    assert (await client.get(url, headers=user_headers)).json()["data"] == first_data
    assert (await client.get(path(pid, "java21"), headers=user_headers)).json()["data"] is None
    assert (await save(client, user_headers, url, "")).json()["data"]["code"] == ""
    assert (await client.get(url, headers=user_headers)).json()["data"]["code"] == ""


async def test_invalid_scope_language_and_body_do_not_echo_private_code(client, user_headers, caplog):
    pid = await seed_problem(scope=["cpp17"])
    secret = "SYNTHETIC_PRIVATE_SOURCE"
    for invalid in (
        path(pid, context="virtual"),
        path(pid, context="team-sets", team_id=uuid4()),
        path(pid, context="problems", contest_id=uuid4()),
        path(pid, language="java21"),
        path(pid, language="no-language"),
    ):
        result = await save(client, user_headers, invalid, secret)
        assert result.status_code == 400, result.text
        assert secret not in result.text
    url = path(pid)
    too_big = secret + "汉" * 22000
    for code in (too_big, "\0" + secret, {"value": secret}):
        result = await save(client, user_headers, url, code)
        assert result.status_code == 400, result.text
        assert secret not in result.text
    assert secret not in caplog.text
    assert (await save(client, user_headers, url, "汉" * 21845 + "x")).status_code == 200


async def test_private_and_personal_entry_revocation_does_not_grant_access(client, admin_headers, user_headers):
    pid = await seed_problem()
    url = path(pid)
    assert (await save(client, user_headers, url, "old private source")).status_code == 200
    personal = path(pid, context="personal")
    assert (await client.get(personal, headers=user_headers)).status_code == 404
    async with SessionLocal.begin() as db:
        uid = await db.scalar(select(User.id).where(User.email == USER))
        db.add(UserProblemBookmark(user_id=uid, problem_id=pid, problem_title_snapshot="old title"))
    assert (await client.get(personal, headers=user_headers)).json()["data"]["code"] == "old private source"
    async with SessionLocal.begin() as db:
        p = await db.get(Problem, pid)
        p.visibility = "private"
    for endpoint in (url, personal):
        assert (await client.get(endpoint, headers=user_headers)).status_code in (403, 404)
        assert (await save(client, user_headers, endpoint, "changed")).status_code in (403, 404)
    assert (await client.get(path(pid, context="verify"), headers=admin_headers)).json()["data"] is None
    assert (await client.get(path(pid, context="verify"), headers=user_headers)).status_code in (403, 404)


async def test_formal_contest_requires_real_participation_and_matching_problem(client, user_headers):
    pid = await seed_problem(visibility="private")
    other = await seed_problem()
    now = datetime.now(UTC)
    async with SessionLocal.begin() as db:
        owner = await db.scalar(select(User.id).where(User.email == ADMIN))
        uid = await db.scalar(select(User.id).where(User.email == USER))
        contest = Contest(
            title="Draft test",
            owner_id=owner,
            rule_type="ACM",
            status="running",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=1),
            register_start_time=now - timedelta(hours=2),
            register_end_time=now - timedelta(minutes=70),
        )
        db.add(contest)
        await db.flush()
        cid = contest.id
        db.add(ContestProblem(contest_id=cid, problem_id=pid, letter="A"))
    url = path(pid, context="contests", contest_id=cid)
    assert (await client.get(url, headers=user_headers)).status_code in (403, 404)
    async with SessionLocal.begin() as db:
        db.add(ContestRegistration(contest_id=cid, user_id=uid, status="registered"))
    response = await save(client, user_headers, url, "contest draft")
    assert response.status_code == 200, response.text
    assert (await client.get(path(pid), headers=user_headers)).status_code in (403, 404)
    assert (await client.get(path(other, context="contests", contest_id=cid), headers=user_headers)).status_code in (
        403,
        404,
    )
    async with SessionLocal.begin() as db:
        reg = (await db.scalars(select(ContestRegistration).where(ContestRegistration.contest_id == cid))).one()
        reg.status = "cancelled"
    assert (await client.get(url, headers=user_headers)).status_code in (403, 404)


async def test_concurrent_duplicate_and_capacity_bound(client, user_headers, monkeypatch):
    from app.services.user import code_drafts

    monkeypatch.setattr(code_drafts, "MAX_DRAFTS", 2)
    pids = [await seed_problem() for _ in range(3)]
    url = path(pids[0])
    pair = await asyncio.gather(save(client, user_headers, url, "first"), save(client, user_headers, url, "second"))
    assert all(r.status_code == 200 for r in pair), [r.text for r in pair]
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(UserCodeDraft)) == 1
    assert (await client.get(url, headers=user_headers)).json()["data"]["code"] in {"first", "second"}
    pair = await asyncio.gather(*(save(client, user_headers, path(pid), "another") for pid in pids[1:]))
    assert all(r.status_code == 200 for r in pair), [r.text for r in pair]
    async with SessionLocal() as db:
        assert set(await db.scalars(select(UserCodeDraft.problem_id))) == set(pids[1:])
    assert (await client.get(url, headers=user_headers)).json()["data"] is None
    assert (await save(client, user_headers, url, "new upload")).status_code == 200
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count()).select_from(UserCodeDraft)) == 2
        assert await db.scalar(select(func.count()).where(UserCodeDraft.problem_id == pids[0])) == 1


async def test_capacity_evicts_oldest_modified_draft_only_for_current_owner(
    client, admin_headers, user_headers, monkeypatch
):
    from app.services.user import code_drafts

    monkeypatch.setattr(code_drafts, "MAX_DRAFTS", 2)
    first, second = [await seed_problem() for _ in range(2)]
    first_cpp, first_java, second_cpp = path(first), path(first, "java21"), path(second)
    assert (await save(client, user_headers, first_cpp, "old cpp")).status_code == 200
    assert (await save(client, user_headers, first_java, "old java")).status_code == 200
    assert (await save(client, admin_headers, first_java, "other owner")).status_code == 200

    # A genuine update refreshes recency; reading or saving identical bytes does not.
    assert (await save(client, user_headers, first_cpp, "new cpp")).status_code == 200
    unchanged = (await client.get(first_java, headers=user_headers)).json()["data"]
    assert (await save(client, user_headers, first_java, "old java")).json()["data"] == unchanged
    assert (await save(client, user_headers, second_cpp, "new entry")).status_code == 200
    assert (await client.get(first_java, headers=user_headers)).json()["data"] is None
    assert (await client.get(first_cpp, headers=user_headers)).json()["data"]["code"] == "new cpp"
    assert (await client.get(second_cpp, headers=user_headers)).json()["data"]["code"] == "new entry"
    assert (await client.get(first_java, headers=admin_headers)).json()["data"]["code"] == "other owner"


async def test_capacity_ties_and_failed_insert_are_atomic(client, user_headers, monkeypatch):
    from sqlalchemy import event
    from sqlalchemy.exc import SQLAlchemyError

    from app.core.database import engine
    from app.services.user import code_drafts

    monkeypatch.setattr(code_drafts, "MAX_DRAFTS", 2)
    first, second, third = sorted([await seed_problem() for _ in range(3)])
    assert (await save(client, user_headers, path(first), "first")).status_code == 200
    assert (await save(client, user_headers, path(second), "second")).status_code == 200
    async with SessionLocal.begin() as db:
        for row in await db.scalars(select(UserCodeDraft)):
            row.updated_at = datetime(2020, 1, 1, tzinfo=UTC)

    def fail_insert(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("INSERT INTO USER_CODE_DRAFTS"):
            raise SQLAlchemyError("synthetic insert failure")

    event.listen(engine.sync_engine, "before_cursor_execute", fail_insert)
    try:
        assert (await save(client, user_headers, path(third), "failed")).status_code == 503
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", fail_insert)
    assert (await client.get(path(first), headers=user_headers)).json()["data"]["code"] == "first"
    assert (await client.get(path(second), headers=user_headers)).json()["data"]["code"] == "second"
    assert (await save(client, user_headers, path(third), "third")).status_code == 200
    assert (await client.get(path(first), headers=user_headers)).json()["data"] is None
    assert (await client.get(path(second), headers=user_headers)).json()["data"]["code"] == "second"


async def test_simultaneous_legacy_import_never_overwrites_normal_save(client, user_headers):
    pid = await seed_problem()
    url = path(pid)
    legacy_headers = {**user_headers, "X-Draft-If-Absent": "true"}
    outcomes = await asyncio.gather(
        save(client, legacy_headers, url, "legacy"),
        save(client, user_headers, url, "normal user upload"),
    )
    assert all(r.status_code == 200 for r in outcomes)
    assert (await client.get(url, headers=user_headers)).json()["data"]["code"] == "normal user upload"


async def test_global_set_and_invited_verification_validate_actual_source(client, admin_headers, user_headers):
    from app.models.problem_set import ProblemSet, ProblemSetItem

    pid = await seed_problem(visibility="private", status="draft")
    different = await seed_problem(visibility="private", status="draft")
    invite = await client.post(
        f"/api/v1/problems/{pid}/verify", json={"invite_expires_hours": 1}, headers=admin_headers
    )
    assert invite.status_code == 200, invite.text
    token = invite.json()["data"]["invite"]["token"]
    headers = {**user_headers, "X-Verification-Invite": token}
    invited = path(pid, context="verify-invite")
    assert (await client.get(invited, headers=user_headers)).status_code == 400
    assert (await save(client, headers, invited, "verification draft")).status_code == 200
    assert (await client.get(path(different, context="verify-invite"), headers=headers)).status_code in (403, 404)
    assert (await client.get(path(pid), headers=user_headers)).status_code in (403, 404)
    from app.core.redis import get_redis, VERIFY_INVITE_KEY_PREFIX

    await get_redis().delete(VERIFY_INVITE_KEY_PREFIX + token)
    assert (await client.get(invited, headers=headers)).status_code in (403, 404)
    public = await seed_problem()
    async with SessionLocal.begin() as db:
        owner = await db.scalar(select(User.id).where(User.email == ADMIN))
        set_ = ProblemSet(title="Public set", owner_id=owner, visibility="public", status="active")
        db.add(set_)
        await db.flush()
        sid = set_.id
        db.add(ProblemSetItem(problem_set_id=sid, problem_id=public, added_by=owner))
    endpoint = path(public, context="problem-sets", set_id=sid)
    result = await save(client, user_headers, endpoint, "set draft")
    assert result.status_code == 200, result.text
    assert (await client.get(path(public), headers=user_headers)).json()["data"]["code"] == "set draft"
    assert (
        await client.get(path(different, context="problem-sets", set_id=sid), headers=user_headers)
    ).status_code in (403, 404)


async def test_organization_team_set_homework_share_only_authorized_draft(client, user_headers, admin_headers):
    from .test_org_problem_set import _create_org_set, _put_items
    from .test_team_endpoints import _seed_org_problem
    from .test_team_problem_set_board import _approve_all, _create_team, _org_admin_headers

    owner_email = "draft-teacher@pigeonoj.dev"
    mentor, org = await _org_admin_headers(client, owner_email, "Coach")
    team = await _create_team(client, mentor, org, "Draft team")
    pid = await _seed_org_problem("Org draft fixture", org_id=org, owner_email=owner_email)
    team_root = f"/api/v1/teams/{team}"
    ref = await client.post(
        team_root + "/problems/references", json={"problem_id": pid, "visibility": "team_visible"}, headers=mentor
    )
    assert ref.status_code == 200, ref.text
    org_url = path(pid, context="orgs", org_id=org)
    verify_url = path(pid, context="verify")
    assert (await save(client, mentor, org_url, "coach draft")).status_code == 200
    assert (await client.get(verify_url, headers=mentor)).json()["data"]["code"] == "coach draft"
    assert (await client.get(org_url, headers=user_headers)).status_code in (403, 404)
    team_url = path(pid, context="teams", team_id=team)
    assert (await client.get(team_url, headers=user_headers)).status_code in (403, 404)
    joined = await client.post(team_root + "/applications", json={}, headers=user_headers)
    assert joined.status_code == 200, joined.text
    await _approve_all(client, team, mentor)
    result = await save(client, user_headers, team_url, "member draft")
    assert result.status_code == 200, result.text
    created = await client.post(team_root + "/problem-sets", json={"title": "Set"}, headers=mentor)
    assert created.status_code == 200, created.text
    sid = created.json()["data"]["id"]
    arranged = await client.put(
        team_root + f"/problem-sets/{sid}/items", json={"items": [{"problem_id": pid, "sort_order": 0}]}, headers=mentor
    )
    assert arranged.status_code == 200, arranged.text
    set_url = path(pid, context="team-sets", team_id=team, set_id=sid)
    assert (await client.get(set_url, headers=user_headers)).json()["data"]["code"] == "member draft"
    source = await _create_org_set(client, mentor, org, "Homework source")
    assert (await _put_items(client, mentor, org, source, [pid]))["code"] == 0
    created_hw = await client.post(
        team_root + "/homeworks",
        json={
            "title": "Homework",
            "org_set_id": source,
            "due_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        },
        headers=mentor,
    )
    assert created_hw.status_code == 200, created_hw.text
    hid = created_hw.json()["data"]["id"]
    hw_url = path(pid, context="homework", team_id=team, homework_id=hid)
    assert (await client.get(hw_url, headers=user_headers)).json()["data"]["code"] == "member draft"
    # Never cross owners even for the global administrator.
    assert (await client.get(team_url, headers=admin_headers)).json()["data"] is None
    assert (await client.get(verify_url, headers=user_headers)).status_code in (403, 404)


async def test_db_write_failure_never_logs_raw_draft(client, user_headers, caplog, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.dialects.postgresql.dml import Insert

    pid = await seed_problem()
    private = "SYNTHETIC_DB_ERROR_PRIVATE_SOURCE"
    execute = AsyncSession.execute

    async def failing(self, stmt, *args, **kwargs):
        if isinstance(stmt, Insert) and stmt.table.name == "user_code_drafts":
            raise SQLAlchemyError(private)
        return await execute(self, stmt, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "execute", failing)
    result = await save(client, user_headers, path(pid), private)
    assert result.status_code == 503
    assert private not in result.text and private not in caplog.text
    assert (await client.get(path(pid), headers=user_headers)).json()["data"] is None
