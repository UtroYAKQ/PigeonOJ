"""本人历史标题快照不可越权或事后刷新。"""
from uuid import UUID

from sqlalchemy import event, select

from app.core.database import SessionLocal, engine
from app.models.judge import Submission
from app.models.problem import Problem, UserProblemBookmark
from app.models.team import TeamMember
from app.models.user import User, UserRole

from .test_contests import _seed_problem
from .test_team_endpoints import _create_team, _org_admin_headers


async def test_revocation_and_recovery_keep_immutable_personal_titles(client, admin_headers, user_headers):
    mentor, org = await _org_admin_headers(client)
    tid = await _create_team(client, mentor, org, "题名快照")
    team = f"/api/v1/teams/{tid}"
    pid = await _seed_problem("原始题名")
    assert (await client.post(team + "/problems/references", headers=mentor, json={"problem_id": pid})).json()["code"] == 0
    pid_uuid = UUID(pid)
    role = UUID("66666666-6666-6666-6666-666666666666")
    async with SessionLocal() as db:
        uid = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        db.add_all([
            TeamMember(team_id=UUID(tid), user_id=uid),
            UserRole(user_id=uid, role_id=role, scope="team", object_id=UUID(tid)),
        ])
        problem = await db.get(Problem, pid_uuid)
        problem.visibility = "private"
        await db.commit()

    bookmark = f"/api/v1/problems/{pid}/bookmark"
    entry = f"/api/v1/users/me/problems/{pid}"
    history = "/api/v1/users/me/submissions"
    body = {"language": "cpp17", "code": "int main(){}", "problem_title_snapshot": "fake client title"}
    assert (await client.post(bookmark, headers=user_headers)).status_code == 200
    attempt = await client.post(entry + "/submissions", headers=user_headers, json=body)
    assert attempt.status_code == 200, attempt.text
    first = attempt.json()["data"]["submission_id"]
    async with SessionLocal() as db:
        row = await db.get(Problem, pid_uuid)
        row.title = "第二次题名"
        await db.commit()
    # 仍有权限时，收藏标题以当前内容为准；重复收藏不刷新快照。
    assert (await client.post(bookmark, headers=user_headers)).status_code == 200
    item = (await client.get("/api/v1/problems/bookmarks", headers=user_headers)).json()["data"]["items"][0]
    assert not item["locked"] and item["title"] == "第二次题名"
    attempt = await client.post(entry + "/submissions", headers=user_headers, json=body)
    assert attempt.status_code == 200, attempt.text
    second = attempt.json()["data"]["submission_id"]
    async with SessionLocal() as db:
        stored = await db.scalar(select(UserProblemBookmark).where(UserProblemBookmark.problem_id == pid_uuid))
        assert stored.problem_title_snapshot == "原始题名"
        for sid, title in [(first, "原始题名"), (second, "第二次题名")]:
            assert (await db.get(Submission, UUID(sid))).problem_title_snapshot == title
        # 模拟迁移前的提交；无权限时必须保留空快照而非猜测当时标题。
        legacy = Submission(user_id=uid, problem_id=pid_uuid, language="cpp17", code="old")
        db.add(legacy)
        await db.flush()
        legacy_id = str(legacy.id)
        await db.commit()

    records = (await client.get(history, headers=user_headers)).json()["data"]["items"]
    assert {r["id"]: r["problem_title"] for r in records} == {
        first: "原始题名", second: "第二次题名", legacy_id: None,
    }
    assert all(not row["locked"] for row in records)
    assert (await client.post(team + "/exit", headers=user_headers)).status_code == 200
    async with SessionLocal() as db:
        row = await db.get(Problem, pid_uuid)
        row.title = "退出后从未见过的新题名"
        await db.commit()

    saved = (await client.get("/api/v1/problems/bookmarks", headers=user_headers)).json()["data"]["items"][0]
    assert saved == {"id": pid, "title": "原始题名", "locked": True}
    for query in ("原始题名", "退出后"):
        result = await client.get("/api/v1/problems/bookmarks", headers=user_headers, params={"keyword": query})
        assert result.json()["data"]["total"] == 0
    statements = []

    def collect(_conn, _cursor, statement, _params, _context, _many):
        statements.append(statement)
    event.listen(engine.sync_engine, "before_cursor_execute", collect)
    try:
        records = (await client.get(history, headers=user_headers)).json()["data"]["items"]
        assert {r["id"]: r["problem_title"] for r in records} == {
            first: "原始题名", second: "第二次题名", legacy_id: None,
        }
        assert all(row["locked"] for row in records)
        for sid, title in [(first, "原始题名"), (second, "第二次题名"), (legacy_id, None)]:
            detail = (await client.get(f"/api/v1/submissions/{sid}", headers=user_headers)).json()["data"]
            assert detail["locked"] and detail["problem_title"] == title
        assert not any("problems.title" in statement.lower() for statement in statements), statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", collect)
    assert (await client.get(entry, headers=user_headers)).status_code == 404
    assert (await client.post(entry + "/submissions", headers=user_headers, json=body)).status_code == 404
    assert (await client.post(bookmark, headers=user_headers)).status_code == 404
    assert (await client.get(f"/api/v1/submissions/{first}", headers=admin_headers)).status_code == 404
    # 管理入口的访问权不变；所有评测详情统一展示提交快照。
    managed = (await client.get(f"/api/v1/problems/{pid}/submissions/{first}", headers=admin_headers)).json()["data"]
    assert managed["problem_title"] == "原始题名" and not managed["locked"]
    async with SessionLocal() as db:
        row = await db.get(Problem, pid_uuid)
        row.visibility = "public"
        await db.commit()

    assert (await client.get(entry, headers=user_headers)).status_code == 200
    saved = (await client.get("/api/v1/problems/bookmarks", headers=user_headers)).json()["data"]["items"][0]
    assert not saved["locked"] and saved["title"] == "退出后从未见过的新题名"
    records = (await client.get(history, headers=user_headers)).json()["data"]["items"]
    assert {r["id"]: r["problem_title"] for r in records} == {
        first: "原始题名", second: "第二次题名", legacy_id: None,
    }
    assert all(not row["locked"] for row in records)


async def test_new_invited_verifier_keeps_only_historical_title(client, admin_headers, user_headers):
    from app.core.redis import VERIFY_INVITE_KEY_PREFIX, get_redis

    pid = await _seed_problem("邀请时题名", status="draft", visibility="private")
    path = f"/api/v1/problems/{pid}/verify"
    invite = await client.post(path, headers=admin_headers, json={"invite_expires_hours": 24})
    token = invite.json()["data"]["invite"]["token"]
    response = await client.post(path, headers=user_headers, json={
        "language": "cpp17", "code": "int main(){}", "invite_token": token,
    })
    assert response.status_code == 200, response.text
    sid = response.json()["data"]["submission_id"]
    async with SessionLocal() as db:
        row = await db.get(Problem, UUID(pid))
        row.title = "验题权限失效后新标题"
        await db.commit()
    await get_redis().delete(f"{VERIFY_INVITE_KEY_PREFIX}{token}")
    result = await client.get(f"/api/v1/submissions/{sid}", headers=user_headers)
    assert result.json()["data"]["problem_title"] == "邀请时题名"
    assert result.json()["data"]["locked"] is True
    assert (await client.get(f"/api/v1/users/me/problems/{pid}", headers=user_headers)).status_code == 404
    assert (await client.get("/api/v1/users/me/submissions", headers=user_headers)).json()["data"]["total"] == 0


async def test_new_direct_submission_history_reads_no_live_title(client, user_headers):
    pid = await _seed_problem("直接提交时的题名")
    response = await client.post("/api/v1/submissions", headers=user_headers, json={
        "problem_id": pid, "language": "cpp17", "code": "int main(){}",
    })
    assert response.status_code == 200, response.text
    sid = response.json()["data"]["submission_id"]
    async with SessionLocal() as db:
        problem = await db.get(Problem, UUID(pid))
        problem.title = "当前公开题名"
        await db.commit()

    statements = []

    def collect(_conn, _cursor, statement, _params, _context, _many):
        statements.append(statement)
    event.listen(engine.sync_engine, "before_cursor_execute", collect)
    try:
        rows = (await client.get("/api/v1/users/me/submissions", headers=user_headers)).json()["data"]["items"]
        assert len(rows) == 1 and not rows[0]["locked"] and rows[0]["problem_title"] == "直接提交时的题名"
        detail = (await client.get(f"/api/v1/submissions/{sid}", headers=user_headers)).json()["data"]
        assert not detail["locked"] and detail["problem_title"] == "直接提交时的题名"
        assert not any("problems.title" in statement.lower() for statement in statements), statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", collect)


def _record_live_title_reads(statements):
    """仅记录详情装配单独回源题名的查询，不含门控必须读取的题目资源。"""
    def collect(_conn, _cursor, statement, _params, _context, _many):
        if "select problems.title " in " ".join(statement.lower().split()):
            statements.append(statement)
    return collect


async def test_formal_result_snapshots_keep_existing_nonowner_access(client, admin_headers, user_headers):
    from datetime import datetime, timedelta, timezone
    from app.models.contest import Contest, ContestRegistration
    from .test_contests import _contest_payload
    from .conftest import api_login, register_user

    pid = await _seed_problem("正式赛旧题名")
    body = _contest_payload(problems=[{"problem_id": pid}], start_offset=-600, end_offset=3600,
                            reg_start_offset=-1200, reg_end_offset=-300)
    created = await client.post("/api/v1/contests", headers=admin_headers, json=body)
    cid = created.json()["data"]["id"]
    root = f"/api/v1/contests/{cid}"
    async with SessionLocal() as db:
        uid = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        db.add(ContestRegistration(contest_id=UUID(cid), user_id=uid))
        await db.commit()
    attempt = await client.post(f"{root}/problems/{pid}/submissions", headers=user_headers,
                                json={"language": "cpp17", "code": "int main(){}"})
    assert attempt.status_code == 200, attempt.text
    sid = attempt.json()["data"]["submission_id"]
    async with SessionLocal() as db:
        problem = await db.get(Problem, UUID(pid))
        problem.title = "正式赛现题名"
        legacy = Submission(user_id=uid, problem_id=UUID(pid), language="cpp17", code="legacy",
                            submit_type="contest", contest_id=UUID(cid), contest_phase="official", rule_type="ACM")
        db.add(legacy)
        await db.flush()
        old_id = str(legacy.id)
        await db.commit()

    await register_user(client, "outsider-snapshot@pigeonoj.dev")
    other_token = await api_login(client, "outsider-snapshot@pigeonoj.dev", "Pass@123")
    outsider = {"Authorization": f"Bearer {other_token}"}
    path = f"{root}/submissions/{sid}"
    assert (await client.get(path, headers=outsider)).status_code == 403
    assert (await client.get(f"/api/v1/submissions/{sid}", headers=admin_headers)).status_code == 404

    statements = []
    collect = _record_live_title_reads(statements)
    event.listen(engine.sync_engine, "before_cursor_execute", collect)
    try:
        manager_result = await client.get(path, headers=admin_headers)
        assert manager_result.status_code == 200 and manager_result.json()["data"]["problem_title"] == "正式赛旧题名"
        assert not manager_result.json()["data"]["locked"]
        assert not statements
        old = await client.get(f"{root}/submissions/{old_id}", headers=admin_headers)
        assert old.status_code == 200 and old.json()["data"]["problem_title"] is None
        assert not statements
        async with SessionLocal() as db:
            row = await db.get(Contest, UUID(cid))
            row.end_time = datetime.now(timezone.utc) - timedelta(seconds=1)
            await db.commit()
        statements.clear()
        result = await client.get(path, headers=outsider)
        assert result.status_code == 200 and result.json()["data"]["problem_title"] == "正式赛旧题名"
        assert not statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", collect)


async def test_homework_result_snapshots_keep_existing_nonowner_access(client):
    from datetime import datetime, timedelta, timezone
    from app.models.team import Homework
    from .test_team_problem_set_board import _approve_all, _org_admin_headers, _user_headers

    mentor, org = await _org_admin_headers(client, "snapshot-mentor@pigeonoj.dev", "快照教练")
    tid = await _create_team(client, mentor, org, "快照作业")
    member = await _user_headers(client, "snapshot-student@pigeonoj.dev", "快照学生")
    outsider = await _user_headers(client, "snapshot-other@pigeonoj.dev", "其他学生")
    team = f"/api/v1/teams/{tid}"
    await client.post(team + "/applications", json={}, headers=member)
    await _approve_all(client, tid, mentor)
    pid = await _seed_problem("作业旧题名")
    body = {"title": "历史题名作业", "problem_ids": [pid],
            "due_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    created = await client.post(team + "/homeworks", headers=mentor, json=body)
    assert created.status_code == 200, created.text
    hid = created.json()["data"]["id"]
    root = team + "/homeworks/" + hid
    attempt = await client.post(f"{root}/problems/{pid}/submissions", headers=member,
                                json={"language": "cpp17", "code": "int main(){}"})
    assert attempt.status_code == 200, attempt.text
    sid = attempt.json()["data"]["submission_id"]
    # 模拟旧作业提交：创建合法记录后将快照清空，代表迁移前行。
    legacy = await client.post(f"{root}/problems/{pid}/submissions", headers=mentor,
                               json={"language": "cpp17", "code": "int main(){}"})
    assert legacy.status_code == 200, legacy.text
    old_id = legacy.json()["data"]["submission_id"]
    async with SessionLocal() as db:
        problem = await db.get(Problem, UUID(pid))
        problem.title = "作业现题名"
        row = await db.get(Submission, UUID(old_id))
        row.problem_title_snapshot = None
        await db.commit()
    path = f"{root}/submissions/{sid}"
    assert (await client.get(path, headers=outsider)).status_code == 403
    statements = []
    collect = _record_live_title_reads(statements)
    event.listen(engine.sync_engine, "before_cursor_execute", collect)
    try:
        result = await client.get(path, headers=mentor)
        assert result.status_code == 200 and result.json()["data"]["problem_title"] == "作业旧题名"
        assert not result.json()["data"]["locked"] and not statements
        async with SessionLocal() as db:
            hw = await db.get(Homework, UUID(hid))
            hw.starts_at = datetime.now(timezone.utc) - timedelta(hours=2)
            hw.due_at = datetime.now(timezone.utc) - timedelta(hours=1)
            await db.commit()
        # 到期后在册成员可查看对方旧记录，但不能回填缺失快照。
        old = await client.get(f"{root}/submissions/{old_id}", headers=member)
        assert old.status_code == 200 and old.json()["data"]["problem_title"] is None
        assert not statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", collect)
