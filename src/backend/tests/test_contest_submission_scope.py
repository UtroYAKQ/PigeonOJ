"""Contest log visibility through the public and team HTTP endpoints."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.contest import Contest, ContestProblem, ContestRegistration
from app.models.judge import Submission
from app.models.team import Team, TeamMember
from app.models.user import Role, User, UserRole

from .conftest import api_login, register_user
from .test_contests import _seed_problem


@pytest.mark.parametrize("kind", ["public", "team"])
async def test_contest_submission_scope_is_applied_before_filters_and_pagination(
    client: httpx.AsyncClient,
    user_headers: dict[str, str],
    admin_headers: dict[str, str],
    kind: str,
) -> None:
    problem = UUID(await _seed_problem("提交记录范围题"))
    other_problem = UUID(await _seed_problem("第二道题"))
    actor_headers = {}
    actors = ["peer", "unregistered", "outsider"]
    if kind == "team":
        actors.append("team_manager")
    for actor in actors:
        email = f"{actor}@contest-visibility.example.com"
        await register_user(client, email)
        token = await api_login(client, email, "Pass@123")
        actor_headers[actor] = {"Authorization": f"Bearer {token}"}

    manager_headers = actor_headers.get("team_manager", admin_headers)
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        users = {u.email.split("@")[0]: u for u in await db.scalars(select(User))}
        admin, me, peer = users["admin"], users["user"], users["peer"]
        team_id = None
        if kind == "team":
            team = Team(name="提交记录范围测试团队", creator_id=admin.id)
            db.add(team)
            await db.flush()
            team_id = team.id
            manager_role = await db.scalar(select(Role.id).where(Role.code == "team_admin"))
            manager_id = users["team_manager"].id
            db.add(TeamMember(team_id=team.id, user_id=manager_id))
            db.add(UserRole(user_id=manager_id, role_id=manager_role, scope="team", object_id=team.id))
            member_role = await db.scalar(select(Role.id).where(Role.code == "team_member"))
            for member in (me, peer, users["unregistered"]):
                db.add(TeamMember(team_id=team.id, user_id=member.id))
                db.add(UserRole(user_id=member.id, role_id=member_role, scope="team", object_id=team.id))
        contest = Contest(
            title="提交记录范围测试",
            owner_id=admin.id,
            contest_type=kind,
            team_id=team_id,
            rule_type="ACM",
            start_time=now + timedelta(minutes=5),
            end_time=now + timedelta(hours=1),
            register_start_time=now - timedelta(hours=2),
            register_end_time=now - timedelta(hours=1),
        )
        db.add(contest)
        await db.flush()
        cid = contest.id
        db.add_all(
            [
                ContestProblem(contest_id=cid, problem_id=problem, letter="A"),
                ContestProblem(contest_id=cid, problem_id=other_problem, letter="B"),
                *(ContestRegistration(contest_id=cid, user_id=user.id) for user in (me, peer, users["outsider"])),
            ]
        )
        submissions = {}
        for label, user, pid, lang, status, phase, offset in [
            ("my_first", me, problem, "cpp17", "accepted", "official", 1),
            ("my_second", me, problem, "cpp17", "wrong_answer", "official", 2),
            ("mine_pre", me, problem, "cpp17", "accepted", "pre", 0),
            ("peer", peer, other_problem, "python3.12", "accepted", "official", 3),
        ]:
            row = Submission(
                user_id=user.id,
                contest_id=cid,
                problem_id=pid,
                language=lang,
                code="test source",
                status=status,
                submit_type="contest",
                contest_phase=phase,
                rule_type="ACM",
                created_at=now - timedelta(minutes=10 - offset),
            )
            submissions[label] = row
            db.add(row)
        await db.commit()
        ids = {label: str(row.id) for label, row in submissions.items()}
        own_user_id = me.id
        peer_nickname = peer.nickname

    path = f"/api/v1/teams/{team_id}/contests/{cid}" if team_id else f"/api/v1/contests/{cid}"
    records = path + "/submissions"

    async def listing(headers, **params):
        response = await client.get(records, headers=headers, params=params)
        assert response.status_code == 200, response.text
        data = response.json()["data"]
        return [r["id"] for r in data["items"]], data["total"]

    def detail(sid):
        return records + "/" + sid

    assert (await client.get(records)).status_code == 401
    assert (await client.get(records, headers=user_headers)).status_code == 403
    assert (await client.get(detail(ids["my_first"]), headers=user_headers)).status_code == 403
    assert set((await listing(manager_headers))[0]) == set(ids.values())
    assert (await client.get(detail(ids["mine_pre"]), headers=manager_headers)).status_code == 200

    async with SessionLocal() as db:
        contest = await db.get(Contest, cid)
        contest.start_time = now - timedelta(hours=1)
        contest.status = "running"
        # Scope is independent of frozen board state.
        contest.board_frozen = True
        await db.commit()

    assert await listing(user_headers, page=1, page_size=1) == ([ids["my_second"]], 2)
    assert await listing(user_headers, page=2, page_size=1) == ([ids["my_first"]], 2)
    assert await listing(user_headers, page=3, page_size=1) == ([], 2)
    for filters in ({"keyword": peer_nickname}, {"language": "python3.12"}, {"problem_id": str(other_problem)}):
        assert await listing(user_headers, **filters) == ([], 0)
    assert await listing(user_headers, status="accepted", problem_id=str(problem)) == ([ids["my_first"]], 1)
    assert await listing(actor_headers["peer"]) == ([ids["peer"]], 1)
    assert set((await listing(manager_headers))[0]) == set(ids.values())
    assert (await client.get(detail(ids["my_first"]), headers=user_headers)).status_code == 200
    for sid in (ids["peer"], ids["mine_pre"], str(problem)):
        response = await client.get(detail(sid), headers=user_headers)
        assert response.status_code == 404
        assert response.json()["code"] == 3001
    assert (await client.get(records, headers=actor_headers["unregistered"])).status_code == 403
    if team_id:
        assert (await client.get(records, headers=actor_headers["outsider"])).status_code == 403
    assert (await client.get(f"{path}/board/{own_user_id}/{problem}/accepted", headers=user_headers)).status_code == 403

    async with SessionLocal() as db:
        contest = await db.get(Contest, cid)
        contest.end_time = now - timedelta(seconds=10)
        await db.commit()

    # Use the actual end time even while the persisted status is still running/frozen.
    expected = ([ids["peer"], ids["my_second"], ids["my_first"]], 3)
    assert await listing(user_headers) == expected
    assert await listing(actor_headers["unregistered"]) == expected
    assert (await client.get(detail(ids["peer"]), headers=user_headers)).status_code == 200
    assert (await client.get(detail(ids["mine_pre"]), headers=user_headers)).status_code == 404
    assert set((await listing(manager_headers))[0]) == set(ids.values())
    if team_id:
        assert (await client.get(records, headers=actor_headers["outsider"])).status_code == 403
        assert (await client.get(detail(ids["peer"]), headers=actor_headers["outsider"])).status_code == 403
    else:
        assert await listing(actor_headers["outsider"]) == expected
