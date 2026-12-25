"""ACM compilation errors remain submission records, but are not scoring attempts."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.enums import SubmissionStatus as Status
from app.models.contest import Contest, ContestRanking, ContestRegistration
from app.models.judge import Submission
from app.models.user import User
from app.repositories.contest_submission import ContestSubmissionRow
from app.services.contest import ContestService
from app.services.contest.scoring import (
    _aggregate_cells,
    _aggregate_final_rows,
    build_reveal_steps,
)
from app.services.contest.virtual import _room_rows

from .test_contests import _contest_payload, _seed_problem


@pytest.mark.no_db
def test_acm_scoring_ignores_ce_and_se_but_not_execution_failures():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    contest = Contest(rule_type="ACM", start_time=start)
    user, other, problem = uuid4(), uuid4(), uuid4()

    def row(status, minute, uid=user, score=0):
        return ContestSubmissionRow(uuid4(), uid, problem, status, score, start + timedelta(minutes=minute))

    wrongs = [Status.WRONG_ANSWER, Status.TIME_LIMIT_EXCEEDED, Status.MEMORY_LIMIT_EXCEEDED,
              Status.OUTPUT_LIMIT_EXCEEDED, Status.RUNTIME_ERROR]
    ac = row(Status.ACCEPTED, 20, score=100)
    submissions = [row(Status.COMPILE_ERROR, 1), row(Status.SYSTEM_ERROR, 2),
                   row(Status.JUDGING, 3), row(Status.PENDING, 4),
                   *(row(status, i + 5) for i, status in enumerate(wrongs)),
                   ac, row(Status.COMPILE_ERROR, 21), row(Status.WRONG_ANSWER, 22),
                   row(Status.COMPILE_ERROR, 23, uid=other)]
    cells = _aggregate_cells(contest, list(reversed(submissions)), 20)
    assert set(cells) == {(user, problem)}
    cell, first = cells[(user, problem)]
    assert first == ac
    assert (cell.accepted, cell.attempts, cell.penalty, cell.score) == (True, 5, 120, 100)
    no_ac = _aggregate_cells(contest, submissions[:9], 20)[(user, problem)][0]
    assert (no_ac.accepted, no_ac.attempts, no_ac.penalty) == (False, 5, 0)

    # IOI retains the pre-existing attempt/score contract; SE stays excluded.
    ioi = Contest(rule_type="IOI", start_time=start)
    cell, _first = _aggregate_cells(ioi, [row(Status.COMPILE_ERROR, 1), row(Status.SYSTEM_ERROR, 2),
                                         row(Status.WRONG_ANSWER, 3, score=70)], 20)[(user, problem)]
    assert (cell.attempts, cell.penalty, cell.score) == (2, 0, 70)


@pytest.mark.no_db
def test_acm_virtual_and_scrollboard_ignore_compile_errors():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    contest = Contest(rule_type="ACM", start_time=start)
    user, other, problem = uuid4(), uuid4(), uuid4()
    problems = [(SimpleNamespace(problem_id=problem, letter="A", score=0), None)]

    def row(status, minute, uid=user, score=0):
        return ContestSubmissionRow(uuid4(), uid, problem, status, score, start + timedelta(minutes=minute))

    pre = [row(Status.COMPILE_ERROR, 1), row(Status.WRONG_ANSWER, 2)]
    ce, se = row(Status.COMPILE_ERROR, 3), row(Status.SYSTEM_ERROR, 4)
    wrong, ac = row(Status.RUNTIME_ERROR, 5), row(Status.ACCEPTED, 6, score=100)
    ce_only = row(Status.COMPILE_ERROR, 7, uid=other)
    pending = [ce, se, wrong, ac, ce_only, row(Status.PENDING, 8)]
    base, _ = _aggregate_final_rows(contest, pre, problems, 20, {})
    final, _ = _aggregate_final_rows(contest, pre + pending, problems, 20, {})
    steps = build_reveal_steps(pending, final, base, {})
    assert len(base) == len(final) == 1
    assert base[0].cells[0].attempts == 1
    assert [s.submission_id for s in steps] == [wrong.id, ac.id]
    assert [s.attempts for s in steps] == [2, 2]
    assert steps[-1].penalty == final[0].total_penalty == 46
    # Virtual participants remain visible as zero-score rows; the virtual clock controls penalty.
    virtual = SimpleNamespace(start_time=start + timedelta(minutes=1), penalty_factor=20)
    rows = _room_rows(contest, virtual, problems, pre + pending, {user, other})
    by_user = {r.user_id: r for r in rows}
    assert by_user[user].total_penalty == 45
    assert by_user[user].cells[0].attempts == 2
    assert by_user[other].cells[0].attempts == 0
    assert by_user[other].total_penalty == 0


async def test_acm_ce_live_frozen_reveal_and_unfreeze(admin_headers, client, user_headers):
    pid = UUID(await _seed_problem("ACM CE regression"))
    response = await client.post("/api/v1/contests", headers=admin_headers, json=_contest_payload(
        problems=[{"problem_id": str(pid)}], start_offset=-7200, end_offset=3600,
        reg_start_offset=-10800, reg_end_offset=-5400, rule="ACM",
    ))
    assert response.json()["code"] == 0, response.text
    cid = UUID(response.json()["data"]["id"])
    async with SessionLocal() as db:
        contest = await db.get(Contest, cid)
        start = contest.start_time
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=cid, user_id=uid))
        await db.commit()

    async def add(status, minute, score=0):
        async with SessionLocal() as db:
            sub = Submission(user_id=uid, problem_id=pid, language="cpp17", code="fixture",
                             submit_type="contest", contest_id=cid, contest_phase="official",
                             rule_type="ACM", status=status, score=score,
                             created_at=start + timedelta(minutes=minute))
            db.add(sub)
            await db.flush()
            await ContestService(db).update_ranking_on_result(sub, status)
            await db.commit()
            return sub.id

    async def board(headers=user_headers, suffix=""):
        response = await client.get(f"/api/v1/contests/{cid}/board{suffix}", headers=headers)
        assert response.json()["code"] == 0, response.text
        return response.json()["data"]

    await add(Status.COMPILE_ERROR, 1)
    await add(Status.SYSTEM_ERROR, 2)
    assert (await board())["rows"] == []
    # Direct ranking updates must not create a CE-only or SE-only row.
    async with SessionLocal() as db:
        assert (await db.execute(select(ContestRanking).where(ContestRanking.contest_id == cid))).scalars().all() == []

    await add(Status.WRONG_ANSWER, 3)
    await add(Status.COMPILE_ERROR, 4)
    cell = (await board())["rows"][0]["cells"][0]
    assert (cell["accepted"], cell["attempts"], cell["penalty"]) == (False, 1, 0)
    async with SessionLocal() as db:
        contest = await db.get(Contest, cid)
        contest.freeze_time = start + timedelta(minutes=30)
        await db.commit()
    async with SessionLocal() as db:
        await ContestService(db).transition()
        await db.commit()
    await add(Status.COMPILE_ERROR, 31)
    await add(Status.SYSTEM_ERROR, 32)
    wrong = await add(Status.RUNTIME_ERROR, 33)
    accepted = await add(Status.ACCEPTED, 35, score=100)
    await add(Status.COMPILE_ERROR, 36)
    # Include a late-arriving CE submitted before the freeze cutoff.
    await add(Status.COMPILE_ERROR, 20)
    frozen = await board()
    assert frozen["board_frozen"] is True
    assert frozen["rows"][0]["cells"][0]["attempts"] == 1
    assert frozen["rows"][0]["cells"][0]["accepted"] is False
    real = await board(admin_headers, "?reveal=true")
    assert real["rows"][0]["total_penalty"] == 75
    assert real["rows"][0]["cells"][0]["attempts"] == 2
    response = await client.get(f"/api/v1/contests/{cid}/scoreboard-show", headers=admin_headers)
    assert response.json()["code"] == 0, response.text
    reveal = response.json()["data"]
    assert [step["submission_id"] for step in reveal["steps"]] == [str(wrong), str(accepted)]
    assert reveal["final_rows"][0]["total_penalty"] == 75

    # Existing manual-unfreeze code must use the same rule.
    async with SessionLocal() as db:
        contest = await db.get(Contest, cid)
        contest.end_time = datetime.now(UTC) - timedelta(seconds=1)
        contest.status = "finished"
        await db.commit()
    response = await client.post(f"/api/v1/contests/{cid}/unfreeze", headers=admin_headers)
    assert response.json()["code"] == 0, response.text
    real = await board()
    assert real["board_frozen"] is False
    assert real["rows"][0]["total_penalty"] == 75
    assert real["rows"][0]["cells"][0]["attempts"] == 2
