"""Public/team encounter visibility and invite decisions through HTTP routes."""
from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.contest import Contest, ContestInviteGrant
from app.models.judge import Submission
from app.models.team import Team, TeamMember
from app.models.user import User
from app.repositories.role import RoleRepository

from .conftest import api_login, register_user
from .test_contests import _contest_payload, _seed_problem

ROOT = "/api/v1/contests"


async def _new_user(client, email):
    await register_user(client, email, nickname=email.split("@")[0])
    return {"Authorization": f"Bearer {await api_login(client, email, 'Pass@123')}"}


async def _create(client, headers, *, title, visibility=None, root=ROOT, **windows):
    body = _contest_payload(problems=windows.pop("problems", []), **windows)
    body["title"] = title
    if visibility is not None:
        body["visibility"] = visibility
    response = await client.post(root, headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def _renew(client, cid, headers):
    response = await client.put(f"{ROOT}/{cid}/invite-link", headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()["data"]["token"]


async def _redeem(client, cid, headers, token):
    return await client.post(f"{ROOT}/{cid}/invite-link/redeem", headers=headers, json={"token": token})


async def test_public_invite_grant_is_scoped_revocable_and_separate_from_registration(
    client, admin_headers, user_headers,
):
    guest_headers = await _new_user(client, "invite-guest@pigeonoj.dev")
    normal = await _create(client, admin_headers, title="Visible contest")
    assert normal["visibility"] == "listed"
    hidden = await _create(
        client, admin_headers, title="Private session", visibility="unlisted",
        start_offset=3600, end_offset=7200, reg_end_offset=3000,
    )
    cid = hidden["id"]
    second = await _create(client, admin_headers, title="Second hidden session", visibility="unlisted")
    other = second["id"]
    assert (await client.get(ROOT)).json()["data"]["total"] == 1
    assert not (await client.get(ROOT, params={"keyword": "Private session"})).json()["data"]["items"]
    assert (await client.get(f"{ROOT}/{cid}")).status_code == 404
    for suffix in ("", "/problems", "/board", "/submissions", "/virtual-sessions"):
        assert (await client.get(f"{ROOT}/{cid}{suffix}", headers=user_headers)).status_code == 404
    assert (await client.post(f"{ROOT}/{cid}/register", headers=user_headers)).status_code == 404

    token = await _renew(client, cid, admin_headers)
    await _renew(client, other, admin_headers)
    assert (await _redeem(client, other, user_headers, token)).status_code == 404
    manager = (await client.get(f"{ROOT}/{cid}", headers=admin_headers)).json()["data"]
    assert manager["invite_link_active"] is True and token not in str(manager)

    for headers in (user_headers, guest_headers):
        result = await _redeem(client, cid, headers, token)
        assert result.json()["data"] == {"contest_type": "public", "team_id": None}
    async with SessionLocal() as db:
        contest = await db.get(Contest, uuid.UUID(cid))
        grants = (await db.scalars(select(ContestInviteGrant).where(
            ContestInviteGrant.contest_id == contest.id
        ))).all()
        assert contest.invite_token_hash != token and len(contest.invite_token_hash) == 64
        assert len(grants) == 2 and all(grant.token_hash == contest.invite_token_hash for grant in grants)

    detail = (await client.get(f"{ROOT}/{cid}", headers=user_headers)).json()["data"]
    assert detail["can_register"] and detail["my_registration"] is None
    assert not detail["can_view_problems"] and not detail["can_submit"]
    assert "invite_link_active" not in detail
    assert (await client.get(f"{ROOT}/{other}", headers=user_headers)).status_code == 404
    joins = await asyncio.gather(*(
        client.post(f"{ROOT}/{cid}/register", headers=user_headers) for _ in range(2)
    ))
    assert sorted(result.status_code for result in joins) == [200, 409]

    # Race two ordinary actions; regardless of lock acquisition order, the old grant is no longer valid.
    updated, redeeming = await asyncio.gather(
        client.delete(f"{ROOT}/{cid}/invite-link", headers=admin_headers),
        _redeem(client, cid, guest_headers, token),
    )
    assert updated.status_code == 200
    assert redeeming.status_code in (200, 404)
    assert (await client.get(f"{ROOT}/{cid}", headers=guest_headers)).status_code == 404
    participant = await client.get(f"{ROOT}/{cid}", headers=user_headers)
    assert participant.json()["data"]["my_registration"] == "registered"
    assert not participant.json()["data"]["can_register"]
    assert (await _redeem(client, cid, guest_headers, token)).status_code == 404
    replacement = await _renew(client, cid, admin_headers)
    assert replacement != token
    assert (await _redeem(client, cid, guest_headers, replacement)).status_code == 200
    assert (await client.get(f"{ROOT}/{cid}", headers=guest_headers)).status_code == 200
    assert (await client.get(ROOT, headers=guest_headers)).json()["data"]["total"] == 1
    assert (await client.get(f"{ROOT}/me", headers=user_headers)).json()["data"]["total"] == 1


async def test_team_invite_requires_same_team_and_team_manager_listing(client, user_headers, admin_headers):
    member_headers = await _new_user(client, "member-one@pigeonoj.dev")
    outsider_headers = await _new_user(client, "member-other@pigeonoj.dev")
    async with SessionLocal() as db:
        ids = {u.email: u.id for u in (await db.scalars(select(User))).all()}
        manager_id = ids["user@pigeonoj.dev"]
        member_id = ids["member-one@pigeonoj.dev"]
        outsider_id = ids["member-other@pigeonoj.dev"]
        team = Team(name="Invite team", creator_id=manager_id)
        other_team = Team(name="Other team", creator_id=outsider_id)
        db.add_all([team, other_team])
        await db.flush()
        roles = RoleRepository(db)
        for uid, tid, role in [
            (manager_id, team.id, "team_creator"),
            (member_id, team.id, "team_member"),
            (outsider_id, other_team.id, "team_creator"),
        ]:
            db.add(TeamMember(user_id=uid, team_id=tid))
            await roles.grant_team_role(uid, tid, role)
        tid, other_tid = team.id, other_team.id
        await db.commit()

    team_root = f"/api/v1/teams/{tid}/contests"
    hidden = await _create(
        client, user_headers, title="Hidden team contest", root=team_root, visibility="unlisted",
        start_offset=3600, end_offset=7200, reg_end_offset=3000,
    )
    assert hidden["contest_type"] == "team"
    cid = hidden["id"]
    token = await _renew(client, cid, user_headers)
    assert (await client.get(team_root, headers=member_headers)).json()["data"]["total"] == 0
    assert (await client.get(f"{team_root}?manage=true", headers=user_headers)).json()["data"]["total"] == 1
    assert (await client.get(f"{team_root}?manage=true", headers=member_headers)).status_code == 403
    assert (await client.get(f"/api/v1/teams/{other_tid}/contests/{cid}", headers=outsider_headers)).status_code == 404
    assert (await _redeem(client, cid, outsider_headers, token)).status_code == 403
    assert (await client.get(f"{ROOT}/{cid}", headers=outsider_headers)).status_code == 404
    assert (await _redeem(client, cid, admin_headers, token)).status_code == 403

    member = await _redeem(client, cid, member_headers, token)
    assert member.json()["data"] == {"contest_type": "team", "team_id": str(tid)}
    assert (await client.post(f"{team_root}/{cid}/register", headers=member_headers)).status_code == 200
    listed = await _create(
        client, user_headers, title="Listed team contest", root=team_root,
        start_offset=3600, end_offset=7200, reg_end_offset=3000,
    )
    assert (await client.post(
        f"{team_root}/{listed['id']}/register", headers=member_headers,
    )).status_code == 200

    async with SessionLocal() as db:
        membership = await db.scalar(select(TeamMember).where(
            TeamMember.team_id == tid, TeamMember.user_id == member_id,
        ))
        membership.status = "left"
        await RoleRepository(db).revoke_team_roles(member_id, tid, {"team_member"})
        await db.commit()

    assert (await client.get(f"{ROOT}/{cid}", headers=member_headers)).status_code == 404
    history = (await client.get(f"{ROOT}/me", headers=member_headers)).json()["data"]
    assert history["total"] == 1
    assert [entry["id"] for entry in history["items"]] == [listed["id"]]
    assert history["items"][0]["locked"] is True
    assert history["items"][0]["description"] is None and history["items"][0]["logo"] is None


async def test_hidden_virtual_history_and_problem_management_require_contest_context(
    client, user_headers, admin_headers,
):
    pid = await _seed_problem("Public topic in a hidden contest", owner_email="user@pigeonoj.dev")
    hidden = await _create(
        client, admin_headers, title="Hidden replay", visibility="unlisted",
        start_offset=-7200, end_offset=-60, problems=[{"problem_id": pid}],
    )
    cid = hidden["id"]
    virtual_path = f"{ROOT}/{cid}/virtual-sessions"
    assert (await client.post(virtual_path, headers=user_headers)).status_code == 404
    token = await _renew(client, cid, admin_headers)
    assert (await _redeem(client, cid, user_headers, token)).status_code == 200
    session = await client.post(virtual_path, headers=user_headers)
    assert session.status_code == 200, session.text
    sid = session.json()["data"]["id"]
    history = f"{ROOT}/me/virtual-sessions"
    assert (await client.get(history, headers=user_headers)).json()["data"]["total"] == 1

    async with SessionLocal() as db:
        admin = await db.scalar(select(User).where(User.email == "admin@pigeonoj.dev"))
        submission = Submission(
            user_id=admin.id, problem_id=uuid.UUID(pid), contest_id=uuid.UUID(cid),
            submit_type="contest", contest_phase="official", rule_type="ACM",
            language="cpp17", code="int main(){}", status="accepted",
        )
        db.add(submission)
        await db.flush()
        record_id = submission.id
        await db.commit()

    path = f"/api/v1/problems/{pid}/submissions"
    assert (await client.get(path, headers=user_headers)).json()["data"]["total"] == 0
    assert (await client.get(f"{path}/{record_id}", headers=user_headers)).status_code == 404
    assert (await client.get(f"{ROOT}/{cid}/submissions/{record_id}", headers=user_headers)).status_code == 200
    assert (await client.delete(f"{ROOT}/{cid}/invite-link", headers=admin_headers)).status_code == 200
    assert (await client.get(history, headers=user_headers)).json()["data"]["total"] == 0
    assert (await client.get(f"{virtual_path}/{sid}", headers=user_headers)).status_code == 404


async def test_hidden_registration_identifier_follows_admission_then_registration(
    client, admin_headers, user_headers,
):
    payload = _contest_payload(problems=[], start_offset=3600, end_offset=7200, reg_end_offset=3000)
    payload.update(visibility="unlisted", identifier_prompt="班级与姓名")
    response = await client.post(ROOT, headers=admin_headers, json=payload)
    assert response.status_code == 200
    cid = response.json()["data"]["id"]
    base = f"{ROOT}/{cid}"
    edit = f"{base}/registration/identifier"
    first = {"participant_identifier": "二班 小明"}
    assert (await client.put(edit, headers=user_headers, json=first)).status_code == 404
    token = await _renew(client, cid, admin_headers)
    assert (await _redeem(client, cid, user_headers, token)).status_code == 200
    assert (await client.put(edit, headers=user_headers, json=first)).status_code == 409
    assert (await client.post(base + "/register", headers=user_headers, json={})).status_code == 400
    assert (await client.post(base + "/register", headers=user_headers, json=first)).status_code == 200
    assert (await client.delete(base + "/invite-link", headers=admin_headers)).status_code == 200
    # A completed registration remains valid without the invitation and keeps its own label.
    assert (await client.get(base, headers=user_headers)).json()["data"]["my_participant_identifier"] == "二班 小明"
    assert (await client.put(edit, headers=user_headers, json={"participant_identifier": "三班 小明"})).status_code == 200
    assert (await client.get(base, headers=user_headers)).json()["data"]["my_participant_identifier"] == "三班 小明"
