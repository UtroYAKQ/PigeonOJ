"""实时榜以提交顺序而非节点回包顺序计分；使用正式提交 API 和生产终态入口。"""
import asyncio
import uuid
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.contest import ContestRegistration
from app.models.judge import Submission
from app.models.user import User
from app.rpc.judge_jobs import apply_job_result, fail_retry_exhausted

from .test_contests import _contest_payload
from .test_judge_result_idempotency import _outcome, _seed_judged_problem


@pytest.mark.parametrize("rule,order", [
    ("ACM", "forward"), ("ACM", "reverse"), ("ACM", "concurrent"), ("IOI", "reverse"),
])
async def test_live_board_uses_submission_order(
    client, admin_headers, user_headers, fake_storage, rule, order,
):
    case_id = uuid.uuid4()
    pid = await _seed_judged_problem(fake_storage, case_id=case_id)
    payload = _contest_payload(problems=[{"problem_id": pid, "score": 100}], rule=rule)
    start = datetime.fromisoformat(payload["start_time"])
    response = await client.post("/api/v1/contests", json=payload, headers=admin_headers)
    assert response.json()["code"] == 0, response.text
    cid = response.json()["data"]["id"]
    async with SessionLocal() as db:
        uid = (await db.scalars(select(User.id).where(User.email == "user@pigeonoj.dev"))).one()
        db.add(ContestRegistration(contest_id=uuid.UUID(cid), user_id=uid))
        await db.commit()

    # 两次 AC 之间还有一条 WA；唯一生效的错误是首过之前的 WA。
    outcomes = []
    for minute, status in (
        (2, "wrong_answer"), (6, "accepted"), (12, "wrong_answer"), (15, "accepted")
    ):
        response = await client.post(
            f"/api/v1/contests/{cid}/problems/{pid}/submissions",
            json={"language": "cpp17", "code": "int main(){}"}, headers=user_headers,
        )
        assert response.json()["code"] == 0, response.text
        sid = response.json()["data"]["submission_id"]
        # 只模拟节点领单以及明确的提交时刻；终态得分、回写与榜单均走真实路径。
        async with SessionLocal() as db:
            sub = await db.get(Submission, uuid.UUID(sid))
            sub.created_at = start + timedelta(minutes=minute)
            sub.status = "judging"
            sub.dispatch_token = "tok"
            await db.commit()
        outcomes.append(_outcome(sid, case_id, status))

    async def deliver(outcome):
        async with SessionLocal() as db:
            return await apply_job_result(db, outcome, storage=fake_storage)

    if order == "concurrent":
        assert all(await asyncio.gather(*(deliver(outcome) for outcome in reversed(outcomes))))
    else:
        for outcome in (outcomes if order == "forward" else reversed(outcomes)):
            assert await deliver(outcome)
    assert not await deliver(outcomes[0])  # 节点重发，不能重复计数

    response = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    assert response.json()["code"] == 0, response.text
    row = response.json()["data"]["rows"][0]
    cell = row["cells"][0]
    assert row["solved"] == 1
    assert cell["accepted"] is True
    assert datetime.fromisoformat(cell["accepted_at"]) == start + timedelta(minutes=6)
    assert cell["attempts"] == 1
    if rule == "ACM":
        assert row["total_penalty"] == 26
    else:
        assert row["total_score"] == 100

    if rule == "ACM" and order == "reverse":
        # 同一提交若重新进入 judging，使用新派发令牌的修正终态应重新定位首过，
        # 不因以前曾标 AC 而一直保留第 6 分钟的罚时。
        sid = outcomes[1].submission_id
        async with SessionLocal() as db:
            sub = await db.get(Submission, uuid.UUID(sid))
            sub.status = "judging"
            sub.dispatch_token = "new-dispatch"
            await db.commit()
        assert await deliver(replace(_outcome(sid, case_id, "wrong_answer"), dispatch_token="new-dispatch"))
        corrected = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
        row = corrected.json()["data"]["rows"][0]
        assert datetime.fromisoformat(row["cells"][0]["accepted_at"]) == start + timedelta(minutes=15)
        assert row["cells"][0]["attempts"] == 3
        assert row["total_penalty"] == 75

        # 有效结果撤为平台故障时既不能加错，也不能保留旧 AC。覆盖节点回包、
        # 网关重派耗尽两条终态路径；最后一条有效记录也撤销后不留空榜行。
        for index, outcome in enumerate(outcomes):
            async with SessionLocal() as db:
                old = await db.get(Submission, uuid.UUID(outcome.submission_id))
                old.status = "judging"
                old.dispatch_token = "recheck"
                await db.commit()
            if index % 2:
                await fail_retry_exhausted(uuid.UUID(outcome.submission_id))
            else:
                assert await deliver(replace(
                    _outcome(outcome.submission_id, case_id, "system_error"), dispatch_token="recheck"
                ))
        after_errors = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
        assert after_errors.json()["data"]["rows"] == []
