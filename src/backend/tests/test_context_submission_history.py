"""验题/正式赛的本人活动记录不污染个人学习记录。"""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.redis import get_redis, VERIFY_INVITE_KEY_PREFIX
from app.models.contest import Contest, ContestProblem, ContestRegistration
from app.models.judge import Submission
from app.models.problem import ProblemVerification
from app.models.user import User

from .test_contests import _seed_problem


async def _items(client, path, headers, **params):
    result = await client.get(path, headers=headers, params=params)
    assert result.status_code == 200, result.text
    payload = result.json()["data"]
    return {r["id"] for r in payload["items"]}, payload["total"]


async def test_own_verification_records_require_current_access(client, admin_headers, user_headers):
    problem = await _seed_problem("验题记录", visibility="private", status="draft")
    other = await _seed_problem("另一题", visibility="private", status="draft")
    root = f"/api/v1/problems/{problem}/verify"
    invite = await client.post(root, headers=admin_headers, json={"invite_expires_hours": 24})
    assert invite.json()["code"] == 0, invite.text
    token = invite.json()["data"]["invite"]["token"]
    async with SessionLocal() as db:
        admin = await db.scalar(select(User.id).where(User.email == "admin@pigeonoj.dev"))
        user = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        verification = UUID(invite.json()["data"]["verification_id"])
        v2 = ProblemVerification(problem_id=UUID(other))
        db.add(v2)
        await db.flush()
        first = Submission(user_id=user, problem_id=UUID(problem), language="cpp17", code="main", submit_type="verify", verification_id=verification)
        second = Submission(user_id=admin, problem_id=UUID(problem), language="cpp17", code="main", submit_type="verify", verification_id=verification)
        unrelated = Submission(user_id=user, problem_id=UUID(other), language="cpp17", code="main", submit_type="verify", verification_id=v2.id)
        practice = Submission(user_id=user, problem_id=UUID(problem), language="cpp17", code="main", submit_type="practice")
        db.add_all([first, second, unrelated, practice])
        await db.flush()
        ids = [str(row.id) for row in (first, second, unrelated, practice)]
        await db.commit()
    path = root + "/submissions"
    assert (await client.get(path, headers=user_headers)).status_code == 403
    assert await _items(client, path, admin_headers) == ({ids[1]}, 1)
    assert await _items(client, path, user_headers, invite_token=token) == ({ids[0]}, 1)
    assert await _items(client, "/api/v1/submissions", user_headers, problem_id=problem) == ({ids[3]}, 1)
    assert (await client.get(f"/api/v1/problems/{other}/verify/submissions", headers=user_headers, params={"invite_token": token})).status_code == 403
    result = "/api/v1/submissions/"
    invite_headers = {**user_headers, "X-Verification-Invite": token}
    # 当前作者和持有效邀请者仍可查看本人验题结果；缺失的旧快照不回源。
    assert not (await client.get(result + ids[1], headers=admin_headers)).json()["data"]["locked"]
    assert (await client.get(result + ids[0], headers=user_headers)).json()["data"]["problem_title"] is None
    own_result = (await client.get(result + ids[0], headers=invite_headers)).json()["data"]
    assert not own_result["locked"] and own_result["problem_title"] is None and own_result["code"] == "main"
    assert (await client.get(result + ids[1], headers=invite_headers)).status_code == 404
    assert (await client.get(result + ids[2], headers=invite_headers)).json()["data"]["problem_title"] is None
    assert (await client.get(result + ids[3], headers=invite_headers)).json()["data"]["problem_title"] is None
    assert (await client.get(f"/api/v1/users/me/problems/{problem}", headers=invite_headers)).status_code == 404
    await get_redis().delete(f"{VERIFY_INVITE_KEY_PREFIX}{token}")
    assert (await client.get(path, headers=user_headers, params={"invite_token": token})).status_code == 403
    revoked_result = (await client.get(result + ids[0], headers=invite_headers)).json()["data"]
    assert revoked_result["locked"] and revoked_result["problem_title"] is None and revoked_result["code"] == "main"


async def test_own_contest_records_include_pre_only_for_manager(client, admin_headers, user_headers):
    pid = UUID(await _seed_problem("赛内记录", visibility="private"))
    other = UUID(await _seed_problem("无关题"))
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        admin = await db.scalar(select(User.id).where(User.email == "admin@pigeonoj.dev"))
        user = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        c = Contest(title="本人提交", owner_id=admin, contest_type="public", rule_type="ACM",
                    start_time=now+timedelta(minutes=5), end_time=now+timedelta(hours=2),
                    register_start_time=now-timedelta(hours=2), register_end_time=now-timedelta(hours=1))
        db.add(c)
        await db.flush()
        cid = c.id
        db.add_all([ContestProblem(contest_id=cid, problem_id=pid, letter="A"),
                    ContestRegistration(contest_id=cid, user_id=user)])
        rows = [Submission(user_id=uid, problem_id=pid, language="cpp17", code="main", submit_type="contest",
                           contest_id=cid, contest_phase=phase, rule_type="ACM")
                for uid, phase in [(admin,"pre"), (user,"pre"), (user,"official")]]
        db.add_all(rows)
        await db.flush()
        ids = [str(r.id) for r in rows]
        await db.commit()
    path = f"/api/v1/contests/{cid}/problems/{pid}/my-submissions"
    assert await _items(client, path, admin_headers) == ({ids[0]}, 1)
    assert (await client.get(path, headers=user_headers)).status_code == 403
    result_url = "/api/v1/submissions/" + ids[2]
    assert (await client.get(result_url, headers=user_headers)).json()["data"]["problem_title"] is None
    async with SessionLocal() as db:
        c = await db.get(Contest, cid)
        c.start_time = now-timedelta(hours=1)
        c.status = "running"
        await db.commit()
    assert await _items(client, path, user_headers) == ({ids[2]}, 1)
    assert await _items(client, "/api/v1/submissions", admin_headers, problem_id=str(pid)) == (set(), 0)
    assert (await client.get(f"/api/v1/contests/{cid}/problems/{other}/my-submissions", headers=user_headers)).status_code == 404
    # 正式赛当前题面读取权不等于个人练习资格，也不因结果读取扩权。
    unlocked = (await client.get(result_url, headers=user_headers)).json()["data"]
    assert not unlocked["locked"] and unlocked["problem_title"] is None
    assert (await client.get(f"/api/v1/users/me/problems/{pid}", headers=user_headers)).status_code == 404
    async with SessionLocal() as db:
        registration = await db.scalar(select(ContestRegistration).where(
            ContestRegistration.contest_id == cid, ContestRegistration.user_id == user,
        ))
        registration.status = "cancelled"
        await db.commit()
    revoked_result = (await client.get(result_url, headers=user_headers)).json()["data"]
    assert revoked_result["locked"] and revoked_result["problem_title"] is None and revoked_result["code"] == "main"
