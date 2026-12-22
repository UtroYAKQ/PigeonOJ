"""Formal contest registration roster for site admins."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.enums import ContestType, RegistrationStatus
from app.models.contest import Contest, ContestRegistration
from app.models.team import Team
from app.models.user import User

from .conftest import register_user


@pytest.mark.parametrize("kind", [ContestType.PUBLIC, ContestType.TEAM])
async def test_admin_formal_registration_roster(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    user_headers: dict[str, str],
    kind: ContestType,
) -> None:
    await register_user(client, "cancelled@pigeonoj.dev", nickname="Cancelled Roster")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    async with SessionLocal() as db:
        users = {
            user.email: user for user in (await db.scalars(select(User))).all()
        }
        first = users["user@pigeonoj.dev"]
        second = users["admin@pigeonoj.dev"]
        cancelled = users["cancelled@pigeonoj.dev"]
        first.nickname = "Roster Alpha"
        first.avatar_url = "/api/v1/files/blobs/public/synthetic-avatar"
        second.nickname = "Roster Beta"
        team = Team(name="Synthetic roster team", creator_id=first.id)
        db.add(team)
        await db.flush()

        def make_contest(title: str) -> Contest:
            return Contest(
                title=title,
                contest_type=kind,
                team_id=team.id if kind == ContestType.TEAM else None,
                owner_id=first.id,
                rule_type="ACM",
                start_time=now + timedelta(hours=1),
                end_time=now + timedelta(hours=2),
                register_start_time=now - timedelta(hours=1),
                register_end_time=now + timedelta(minutes=50),
            )

        contest = make_contest("Synthetic roster contest")
        other = make_contest("Synthetic unrelated contest")
        empty = make_contest("Synthetic empty contest")
        db.add_all([contest, other, empty])
        await db.flush()
        for current, user, status, minutes in [
            (contest, first, RegistrationStatus.REGISTERED, 20),
            (contest, second, RegistrationStatus.REGISTERED, 10),
            (contest, cancelled, RegistrationStatus.CANCELLED, 5),
            (other, cancelled, RegistrationStatus.REGISTERED, 2),
        ]:
            db.add(ContestRegistration(
                contest_id=current.id,
                user_id=user.id,
                status=status,
                created_at=now - timedelta(minutes=minutes),
            ))
        contest_id, empty_id, first_id, second_id = contest.id, empty.id, first.id, second.id
        await db.commit()

    root = "/api/v1/admin/contests"
    path = f"{root}/{contest_id}/registrations"
    assert (await client.get(path)).status_code == 401
    # Even owning the contest and its team does not grant access to this site-admin endpoint.
    denied = await client.get(path, headers=user_headers)
    assert denied.status_code == 403 and denied.json()["code"] == 2003
    missing = await client.get(f"{root}/{uuid.uuid4()}/registrations", headers=admin_headers)
    assert missing.status_code == 404
    empty_result = await client.get(f"{root}/{empty_id}/registrations", headers=admin_headers)
    assert empty_result.json()["data"]["items"] == []

    for number, expected_id in [(1, second_id), (2, first_id)]:
        response = await client.get(
            path, headers=admin_headers, params={"page": number, "page_size": 1},
        )
        assert response.status_code == 200, response.text
        result = response.json()["data"]
        assert (result["total"], result["page"], result["page_size"]) == (2, number, 1)
        assert len(result["items"]) == 1
        row = result["items"][0]
        assert set(row) == {"user_id", "nickname", "avatar_url", "registered_at", "participant_identifier"}
        assert row["user_id"] == str(expected_id)
        assert datetime.fromisoformat(row["registered_at"]) == now - timedelta(minutes=10 * number)

    response = await client.get(
        path, headers=admin_headers, params={"keyword": "  ALPHA  "},
    )
    data = response.json()["data"]
    assert data["total"] == 1
    assert data["items"][0]["avatar_url"] == "/api/v1/files/blobs/public/synthetic-avatar"
    for term in ("%", "Cancelled"):
        response = await client.get(path, headers=admin_headers, params={"keyword": term})
        assert response.json()["data"]["total"] == 0

    summary = await client.get(root, headers=admin_headers)
    item = next(row for row in summary.json()["data"]["items"] if row["id"] == str(contest_id))
    assert item["registered_count"] == 2
