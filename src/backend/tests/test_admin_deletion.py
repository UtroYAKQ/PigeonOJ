import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.contest import Contest, ContestRegistration, ContestProblem
from app.models.problem import Problem
from app.models.problem_set import ProblemSet, ProblemSetItem
from app.models.storage_catalog import StorageObject, StorageReference
from app.models.user import User

BASE = "/api/v1/admin/deletion"


async def seed(db):
    owner = await db.scalar(select(User.id).where(User.email == "admin@pigeonoj.dev"))
    problem = Problem(
        title="数组求和", description="求和", owner_id=owner, spj_oss_id="blobs/private/" + "a" * 64
    )
    sheet = ProblemSet(title="基础练习", owner_id=owner)
    db.add_all([problem, sheet])
    await db.flush()
    return owner, problem, sheet


def contest(owner, days=2, status="scheduled"):
    start = datetime.now(timezone.utc) + timedelta(days=days)
    return Contest(
        title="周末训练赛",
        owner_id=owner,
        rule_type="ACM",
        status=status,
        start_time=start,
        end_time=start + timedelta(hours=3),
        register_start_time=start - timedelta(days=2),
        register_end_time=start,
    )


async def test_delete_links_and_resource_index(client, admin_headers, user_headers):
    async with SessionLocal() as db:
        owner, problem, sheet = await seed(db)
        db.add(ProblemSetItem(problem_set_id=sheet.id, problem_id=problem.id, added_by=owner))
        await db.commit()
        pid, sid, key = problem.id, sheet.id, problem.spj_oss_id
        assert await db.scalar(select(StorageReference).where(StorageReference.source_id == pid))
    for kind, uid in (("problems", pid), ("problem-sets", sid)):
        assert (await client.delete(f"{BASE}/{kind}/{uid}", headers=user_headers)).json()["code"] == 2003
    url = f"{BASE}/problems/{pid}"
    assert (await client.delete(url, headers=admin_headers)).json()["code"] == 3002
    assert (await client.delete(f"{BASE}/problem-sets/{sid}", headers=admin_headers)).json()["code"] == 0
    result = await client.post(f"{BASE}/problems/eligible", json=[str(pid)], headers=admin_headers)
    assert result.json()["data"] == [str(pid)]
    responses = await asyncio.gather(*(client.delete(url, headers=admin_headers) for _ in range(2)))
    assert sorted(r.status_code for r in responses) == [200, 404]
    async with SessionLocal() as db:
        assert await db.get(StorageObject, key)
        assert not await db.scalar(select(StorageReference).where(StorageReference.source_id == pid))
        assert not await db.get(Problem, pid)


@pytest.mark.parametrize(
    "days,status,registered,allowed",
    [
        (2, "scheduled", False, True),
        (2, "scheduled", True, False),
        (-0.05, "scheduled", False, False),
        (-0.05, "running", False, False),
        (-2, "finished", False, False),
    ],
)
async def test_contest_deletion(client, admin_headers, user_headers, days, status, registered, allowed):
    async with SessionLocal() as db:
        owner, problem, _ = await seed(db)
        row = contest(owner, days, status)
        db.add(row)
        await db.flush()
        db.add(ContestProblem(contest_id=row.id, problem_id=problem.id, letter="A"))
        if registered:
            db.add(ContestRegistration(contest_id=row.id, user_id=owner))
        await db.commit()
        cid, pid = row.id, problem.id
    url = f"{BASE}/contests/{cid}"
    assert (await client.delete(url, headers=user_headers)).json()["code"] == 2003
    assert (await client.delete(url, headers=admin_headers)).json()["code"] == (0 if allowed else 3002)
    async with SessionLocal() as db:
        assert await db.get(Problem, pid)
        assert bool(await db.get(Contest, cid)) != allowed
        assert bool(await db.scalar(select(ContestProblem))) != allowed
        assert bool(await db.scalar(select(ContestRegistration))) == registered


async def test_wait_for_registration(client, admin_headers):
    async with SessionLocal() as db:
        owner, _, _ = await seed(db)
        row = contest(owner)
        db.add(row)
        await db.commit()
        cid = row.id
        db.add(ContestRegistration(contest_id=cid, user_id=owner))
        await db.flush()
        request = asyncio.create_task(client.delete(f"{BASE}/contests/{cid}", headers=admin_headers))
        await asyncio.sleep(0.1)
        assert not request.done()
        await db.commit()
    assert (await request).json()["code"] == 3002


@pytest.mark.parametrize("reason", ["cases", "submission", "archived", "draft_code"])
async def test_problem_history(client, admin_headers, reason):
    from app.models.code_draft import UserCodeDraft
    from app.models.judge import Submission
    from app.models.problem import TestCase

    async with SessionLocal() as db:
        owner, problem, _ = await seed(db)
        pid = problem.id
        if reason == "cases":
            db.add(TestCase(problem_id=pid, input_oss_id="blobs/private/" + "b" * 64))
        elif reason == "submission":
            row = contest(owner)
            db.add(row)
            await db.flush()
            db.add(
                Submission(
                    problem_id=pid,
                    contest_id=row.id,
                    user_id=owner,
                    language="python3.12",
                    code="",
                    submit_type="contest",
                    contest_phase="official",
                    score=90,
                )
            )
        elif reason == "draft_code":
            db.add(UserCodeDraft(problem_id=pid, user_id=owner, language="python3.12", code=""))
        else:
            problem.status = "archived"
        await db.commit()
        if reason == "submission":
            assert (await client.delete(f"{BASE}/contests/{row.id}", headers=admin_headers)).json()[
                "code"
            ] == 3002
            assert await db.scalar(select(Submission.score)) == 90
    assert (await client.delete(f"{BASE}/problems/{pid}", headers=admin_headers)).json()["code"] == 3002


async def test_keep_import_source(client, admin_headers):
    async with SessionLocal() as db:
        owner, _, sheet = await seed(db)
        db.add(ProblemSet(title="副本", owner_id=owner, source_set_id=sheet.id))
        await db.commit()
        sid = sheet.id
    assert (await client.delete(f"{BASE}/problem-sets/{sid}", headers=admin_headers)).json()["code"] == 3002


async def test_keep_homework_sheet(client, admin_headers):
    from app.models.team import Homework, Team

    async with SessionLocal() as db:
        owner, _, sheet = await seed(db)
        team = Team(name="算法组", creator_id=owner)
        db.add(team)
        await db.flush()
        now = datetime.now(timezone.utc)
        db.add(
            Homework(
                team_id=team.id,
                creator_id=owner,
                set_id=sheet.id,
                title="练习",
                instructions="",
                starts_at=now,
                due_at=now + timedelta(days=1),
                show_editorial=False,
                allow_late=False,
            )
        )
        await db.commit()
        sid = sheet.id
    assert (await client.delete(f"{BASE}/problem-sets/{sid}", headers=admin_headers)).json()["code"] == 3002
    async with SessionLocal() as db:
        assert await db.scalar(select(Homework.set_id)) == sid


@pytest.mark.parametrize("history", ["ranking", "snapshot"])
async def test_protect_board_history(client, admin_headers, history):
    from app.models.contest import ContestBoardSnapshot, ContestRanking

    async with SessionLocal() as db:
        owner, problem, _ = await seed(db)
        row = contest(owner)
        db.add(row)
        await db.flush()
        cid = row.id
        if history == "ranking":
            db.add(ContestRanking(contest_id=cid, user_id=owner, problem_id=problem.id, score=80))
        else:
            db.add(
                ContestBoardSnapshot(
                    contest_id=cid, frozen_at=datetime.now(timezone.utc), rows=[{"score": 80}]
                )
            )
        await db.commit()
    url = f"{BASE}/contests"
    assert (await client.post(f"{url}/eligible", json=[str(cid)], headers=admin_headers)).json()["data"] == []
    assert (await client.delete(f"{url}/{cid}", headers=admin_headers)).json()["code"] == 3002
    async with SessionLocal() as db:
        if history == "ranking":
            assert await db.scalar(select(ContestRanking.score)) == 80
        else:
            assert await db.scalar(select(ContestBoardSnapshot.rows)) == [{"score": 80}]
