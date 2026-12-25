"""An in-flight final-board request must not overwrite a later official result."""
import asyncio
import json
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.redis import get_redis
from app.models.contest import Contest, ContestRegistration
from app.models.judge import Submission
from app.models.user import User
from app.rpc.judge_jobs import CaseOutcome, JudgeOutcome, apply_job_result
from app.services.contest import ContestService
from app.services.contest.board import BOARD_CACHE_TTL_FINISHED, _board_cache_key
from .test_contests import _contest_payload, _seed_case_data, _seed_problem


async def test_late_verdict_revokes_an_inflight_final_board_fill(
    client, user_headers, admin_headers, fake_storage, monkeypatch,
):
    pid = await _seed_problem("final board cache")
    cases = await _seed_case_data(fake_storage, pid)
    response = await client.post("/api/v1/contests", headers=admin_headers,
        json=_contest_payload(problems=[{"problem_id": pid}]))
    assert response.json()["code"] == 0
    cid = UUID(response.json()["data"]["id"])
    root = f"/api/v1/contests/{cid}"
    async with SessionLocal() as db:
        uid = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        db.add(ContestRegistration(contest_id=cid, user_id=uid))
        await db.commit()
    response = await client.post(f"{root}/problems/{pid}/submissions",
        headers=user_headers, json={"language": "cpp17", "code": "int main(){}"})
    assert response.json()["code"] == 0
    sid = UUID(response.json()["data"]["submission_id"])
    # A valid official entry is still judging after the clock crosses the deadline.
    async with SessionLocal() as db:
        entry = await db.get(Submission, sid)
        entry.status, entry.dispatch_token = "judging", "synthetic-token"
        contest = await db.get(Contest, cid)
        contest.end_time = datetime.now(timezone.utc)
        await db.commit()
        await ContestService(db).transition()

    old_read, resume = asyncio.Event(), asyncio.Event()
    original = ContestService._compute_board

    async def pause_old_reader(self, contest):
        board = await original(self, contest)
        if not old_read.is_set():
            old_read.set()
            await asyncio.wait_for(resume.wait(), 10)
        return board

    monkeypatch.setattr(ContestService, "_compute_board", pause_old_reader)
    old = asyncio.create_task(client.get(f"{root}/board", headers=user_headers))
    cache = get_redis()
    key = _board_cache_key(cid)
    lock = f"{key}:lock"
    try:
        await asyncio.wait_for(old_read.wait(), 10)
        async with SessionLocal() as db:
            assert await apply_job_result(db,
                JudgeOutcome(submission_id=str(sid), status="accepted",
                    dispatch_token="synthetic-token", time_used_ms=1, memory_used_kb=10,
                    error_message=None,
                    cases=tuple(CaseOutcome(test_case_id=case, status="accepted",
                        time_used_ms=1, memory_used_kb=10, output=b"") for case in cases)),
                storage=fake_storage, defer_frozen_rebuild=True)
        # A later rebuilding request can already hold the replacement lease.
        assert await cache.set(lock, "next-reader", nx=True, ex=10)
    finally:
        resume.set()
        old_response = await old
    assert old_response.json()["data"]["rows"] == []  # request started before verdict
    assert await cache.get(key) is None  # its old payload was never published
    assert await cache.get(lock) == "next-reader"  # nor was another owner's lease deleted
    await cache.delete(lock)

    for headers, suffix in [(user_headers, ""), (admin_headers, "?reveal=true")]:
        body = (await client.get(f"{root}/board{suffix}", headers=headers)).json()
        assert body["code"] == 0
        assert body["data"]["rows"][0]["cells"][0]["accepted"]
    assert 0 < await cache.ttl(key) <= BOARD_CACHE_TTL_FINISHED
    # A legacy permanent entry is rebuilt; normal reads never extend its finite TTL.
    # This is a structurally valid but stale board, so successful parsing is not enough.
    await cache.set(key, json.dumps(old_response.json()["data"]))
    refreshed = await client.get(f"{root}/board", headers=user_headers)
    assert refreshed.json()["data"]["rows"][0]["cells"][0]["accepted"]
    assert 0 < await cache.ttl(key) <= BOARD_CACHE_TTL_FINISHED
    await cache.expire(key, 30)
    await client.get(f"{root}/board", headers=user_headers)
    assert 0 < await cache.ttl(key) <= 30
