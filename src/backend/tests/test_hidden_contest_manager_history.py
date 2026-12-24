"""Hidden contest personal history follows current admission, not past management."""
from __future__ import annotations

import uuid

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.contest import ContestRegistration
from app.models.team import Team, TeamMember
from app.models.user import User
from app.repositories.role import RoleRepository

from .test_contest_invites import ROOT, _create, _new_user, _redeem, _renew
from .test_contests import _seed_problem


async def _start(client, cid, headers):
    response = await client.post(f"{ROOT}/{cid}/virtual-sessions", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["data"]["id"]


async def _history(client, headers, *, virtual=True, keyword=""):
    path = f"{ROOT}/me" + ("/virtual-sessions" if virtual else "")
    response = await client.get(path, headers=headers, params={"keyword": keyword})
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def test_hidden_public_owner_and_current_site_admin_history(client, user_headers, admin_headers):
    pid = await _seed_problem("Hidden history public topic")
    contest = await _create(
        client, admin_headers, title="Hidden manager replay", visibility="unlisted",
        start_offset=-7200, end_offset=-60, problems=[{"problem_id": pid}],
    )
    cid = contest["id"]
    owner_sid = await _start(client, cid, admin_headers)
    assert [item["id"] for item in (await _history(client, admin_headers))["items"]] == [owner_sid]
    assert (await _history(client, user_headers))["total"] == 0

    async with SessionLocal() as db:
        uid = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        roles = RoleRepository(db)
        await roles.grant_global_role(uid, "admin")
        await db.commit()

    # Management alone does not create a history record or reveal another user's room.
    assert (await _history(client, user_headers))["total"] == 0
    sid = await _start(client, cid, user_headers)
    history = await _history(client, user_headers, keyword="Hidden manager")
    assert history["total"] == 1
    assert [item["id"] for item in history["items"]] == [sid]

    async with SessionLocal() as db:
        roles = RoleRepository(db)
        regular_role = await roles.get_by_code("user")
        await roles.replace_global_roles(uid, [regular_role.id])
        await db.commit()

    # Prior management is not a permanent hidden-contest grant.
    assert (await _history(client, user_headers, keyword="Hidden manager"))["total"] == 0
    assert (await client.get(f"{ROOT}/{cid}/virtual-sessions/{sid}", headers=user_headers)).status_code == 404
    token = await _renew(client, cid, admin_headers)
    assert (await _redeem(client, cid, user_headers, token)).status_code == 200
    assert (await _history(client, user_headers))["total"] == 1
    assert (await client.delete(f"{ROOT}/{cid}/invite-link", headers=admin_headers)).status_code == 200
    assert (await _history(client, user_headers))["total"] == 0


async def test_hidden_team_history_requires_current_role_and_personal_participation(
    client, user_headers, admin_headers,
):
    manager_headers = await _new_user(client, "hidden-history-manager@pigeonoj.dev")
    member_headers = await _new_user(client, "hidden-history-member@pigeonoj.dev")
    pid = await _seed_problem("Hidden history team topic")
    async with SessionLocal() as db:
        ids = {u.email: u.id for u in (await db.scalars(select(User))).all()}
        creator = ids["user@pigeonoj.dev"]
        manager = ids["hidden-history-manager@pigeonoj.dev"]
        member = ids["hidden-history-member@pigeonoj.dev"]
        team = Team(name="Hidden history team", creator_id=creator)
        db.add(team)
        await db.flush()
        tid = team.id
        roles = RoleRepository(db)
        for uid, role in (
            (creator, "team_creator"), (manager, "team_admin"), (member, "team_member"),
        ):
            db.add(TeamMember(user_id=uid, team_id=tid))
            await roles.grant_team_role(uid, tid, role)
        await db.commit()

    team_root = f"/api/v1/teams/{tid}/contests"
    contest = await _create(
        client, user_headers, title="Hidden team manager replay", root=team_root,
        visibility="unlisted", start_offset=-7200, end_offset=-60,
        problems=[{"problem_id": pid}],
    )
    cid = contest["id"]
    creator_sid = await _start(client, cid, user_headers)
    assert [item["id"] for item in (await _history(client, user_headers))["items"]] == [creator_sid]
    assert (await _history(client, manager_headers))["total"] == 0
    assert (await _history(client, admin_headers))["total"] == 0  # no team role
    manager_sid = await _start(client, cid, manager_headers)
    assert [item["id"] for item in (await _history(client, manager_headers))["items"]] == [manager_sid]

    token = await _renew(client, cid, user_headers)
    assert (await _redeem(client, cid, member_headers, token)).status_code == 200
    # A current invitation without actual participation is not a history record.
    assert (await _history(client, member_headers))["total"] == 0
    member_sid = await _start(client, cid, member_headers)
    assert [item["id"] for item in (await _history(client, member_headers))["items"]] == [member_sid]
    async with SessionLocal() as db:
        # A historical formal registration remains a grant even after invite revocation.
        db.add(ContestRegistration(contest_id=uuid.UUID(cid), user_id=member))
        roles = RoleRepository(db)
        await roles.revoke_team_roles(manager, tid, {"team_admin"})
        await roles.grant_team_role(manager, tid, "team_member")
        await db.commit()
    assert (await _history(client, manager_headers))["total"] == 0
    assert (await client.get(f"{ROOT}/{cid}/virtual-sessions/{manager_sid}", headers=manager_headers)).status_code == 404
    assert (await client.delete(f"{ROOT}/{cid}/invite-link", headers=user_headers)).status_code == 200
    assert (await _history(client, member_headers))["total"] == 1
    assert (await _history(client, member_headers, virtual=False))["total"] == 1

    async with SessionLocal() as db:
        # An active membership row alone is insufficient after its role is revoked.
        await RoleRepository(db).revoke_team_roles(member, tid, {"team_member"})
        await db.commit()
    for virtual in (True, False):
        history = await _history(client, member_headers, virtual=virtual, keyword="Hidden team")
        assert history["total"] == 0 and not history["items"]
    assert (await client.get(f"{ROOT}/{cid}/virtual-sessions/{member_sid}", headers=member_headers)).status_code == 404
