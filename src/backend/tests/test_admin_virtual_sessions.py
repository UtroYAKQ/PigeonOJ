"""Virtual session moderation exposes only platform-admin metadata and aggregates."""
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.contest import Contest, ContestRegistration, VirtualParticipant, VirtualSession
from app.models.judge import Submission
from app.models.problem import Problem
from app.models.team import Team
from app.models.user import Role, User, UserRole
from app.services.admin import virtual_sessions

from .conftest import DEMO_USERS

ADMIN_SESSIONS = "/api/v1/admin/virtual-sessions"
NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)


@pytest_asyncio.fixture
async def sessions(monkeypatch):
    monkeypatch.setattr(virtual_sessions, "utcnow", lambda: NOW)
    async with SessionLocal() as db:
        admin, creator = [
            await db.scalar(select(User).where(User.email == demo[0])) for demo in DEMO_USERS
        ]
        assert admin and creator
        creator.nickname = "Replay Creator"
        team = Team(name="Orbit Training", creator_id=creator.id, visibility="private", status="disbanded")
        db.add(team)
        await db.flush()
        role = await db.scalar(select(Role).where(Role.code == "team_creator"))
        db.add(UserRole(user_id=creator.id, role_id=role.id, scope="team", object_id=team.id))

        def contest(kind, title, team_id=None):
            return Contest(
                title=title, contest_type=kind, team_id=team_id, owner_id=creator.id, rule_type="ACM",
                start_time=NOW - timedelta(days=2), end_time=NOW - timedelta(days=1),
                register_start_time=NOW - timedelta(days=3), register_end_time=NOW - timedelta(days=2),
                status="finished",
            )

        public = contest("public", "100% Replay Cup")
        private = contest("team", "Team Replay Cup", team.id)
        problem = Problem(title="Seeded test problem", description="Fixture", owner_id=admin.id)
        db.add_all([public, private, problem])
        await db.flush()

        # Lower/upper UTC boundary and two identically timed sessions; deterministic ID tie-break.
        windows = {
            "running": (public, 0, 1, None),
            "scheduled": (private, 1, 2, None),
            "finished": (public, -1, 0, None),
            "legacy": (private, 0, 1, NOW),
        }
        records = {}
        for number, (key, (original, start, end, finished_at)) in enumerate(windows.items(), 1):
            record = VirtualSession(
                id=UUID(int=number),
                contest_id=original.id,
                user_id=creator.id,
                start_time=NOW + timedelta(hours=start),
                end_time=NOW + timedelta(hours=end),
                finished_at=finished_at,
                created_at=NOW - timedelta(hours=2),
                penalty_factor=20,
            )
            records[key] = record.id
            db.add(record)
        await db.flush()

        for sid in records.values():
            db.add(VirtualParticipant(session_id=sid, user_id=creator.id, joined_at=NOW))
        third_user = User(email=f"virtual-guest-{uuid4()}@example.invalid", password="unused", nickname="Guest")
        db.add(third_user)
        await db.flush()
        db.add(VirtualParticipant(session_id=records["running"], user_id=third_user.id, joined_at=NOW))
        db.add(ContestRegistration(contest_id=public.id, user_id=admin.id, status="registered"))
        for phase, sid in [
            ("official", None),
            ("virtual", records["running"]),
            ("virtual", records["finished"]),
        ]:
            db.add(Submission(
                user_id=creator.id, problem_id=problem.id, contest_id=public.id, submit_type="contest",
                code="fixture source must never be exposed", language="cpp17", rule_type="ACM",
                contest_phase=phase, virtual_session_id=sid,
            ))
        await db.commit()
        return {key: str(value) for key, value in records.items()}


@pytest.mark.asyncio
async def test_only_platform_admin_can_read_and_unknown_is_not_found(
    client, admin_headers, user_headers, sessions
):
    detail = f"{ADMIN_SESSIONS}/{sessions['scheduled']}"
    for url in (ADMIN_SESSIONS, detail):
        assert (await client.get(url)).status_code == 401
        denied = await client.get(url, headers=user_headers)
        assert denied.status_code == 403
        assert denied.json()["code"] == 2003

    response = await client.get(detail, headers=admin_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["team_name"] == "Orbit Training"
    assert data["status"] == "scheduled"
    assert data["participant_count"] == 1

    unknown = await client.get(
        f"{ADMIN_SESSIONS}/{uuid4()}", headers={**admin_headers, "Accept-Language": "en-US"}
    )
    assert unknown.status_code == 404
    assert unknown.json()["code"] == 3001
    assert unknown.json()["message"] == "Virtual session not found"
    assert (await client.delete(detail, headers=admin_headers)).status_code == 405
    assert (await client.post(ADMIN_SESSIONS, headers=admin_headers, json={})).status_code == 405


@pytest.mark.asyncio
async def test_admin_filters_status_boundaries_and_deterministic_pages(client, admin_headers, sessions):
    async def get(**params):
        response = await client.get(ADMIN_SESSIONS, params=params, headers=admin_headers)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def ids(paged):
        return [row["id"] for row in paged["items"]]

    page1 = await get(page_size=2, page=1)
    page2 = await get(page_size=2, page=2)
    assert page1["total"] == page2["total"] == 4
    assert ids(page1) == [sessions["scheduled"], sessions["legacy"]]
    assert ids(page2) == [sessions["running"], sessions["finished"]]
    assert (await get(page_size=2, page=3))["total"] == 4
    assert ids(await get(source="public", status="running")) == [sessions["running"]]
    assert ids(await get(status="finished")) == [sessions["legacy"], sessions["finished"]]
    assert ids(await get(title=" 100% replay ", creator="CREATOR")) == [
        sessions["running"], sessions["finished"],
    ]
    assert (await get(title="%"))["total"] == 2  # literal %, not a wildcard
    assert ids(await get(source="team", team="orbit", title="replay", status="scheduled")) == [
        sessions["scheduled"],
    ]
    assert (await get(source="public", team="Orbit"))["total"] == 0
    assert (await get(creator="does not exist"))["total"] == 0


@pytest.mark.asyncio
async def test_detail_counts_only_actual_joiners_and_virtual_submissions(client, admin_headers, sessions):
    response = await client.get(f"{ADMIN_SESSIONS}/{sessions['running']}", headers=admin_headers)
    assert response.status_code == 200, response.text
    detail = response.json()["data"]
    assert detail["participant_count"] == 2  # creator + actual joiner, not original registrations
    assert detail["submission_count"] == 1  # excludes official and another virtual session
    assert detail["creator_nickname"] == "Replay Creator"
    assert detail["team_id"] is detail["team_name"] is detail["finished_at"] is None
    assert datetime.fromisoformat(detail["start_time"]) == NOW
    assert set(detail) == {
        "id", "contest_id", "contest_title", "team_id", "team_name", "creator_id",
        "creator_nickname", "participant_count", "start_time", "end_time", "status",
        "created_at", "finished_at", "submission_count",
    }
    legacy = (await client.get(f"{ADMIN_SESSIONS}/{sessions['legacy']}", headers=admin_headers)).json()["data"]
    assert datetime.fromisoformat(legacy["finished_at"]) == NOW
    assert legacy["submission_count"] == 0
