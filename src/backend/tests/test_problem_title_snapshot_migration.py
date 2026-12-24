"""Regression for the frozen one-time 0083 migration-time ACL."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from runpy import run_path
from uuid import UUID

from sqlalchemy import select, text

from app.core.database import SessionLocal
from app.models.contest import Contest, ContestProblem, ContestRegistration
from app.models.judge import Submission
from app.models.problem import Problem, UserProblemBookmark
from app.models.team import TeamMember, TeamProblemRef
from app.models.user import User, UserRole

from .test_contests import _seed_problem
from .test_team_endpoints import _create_team, _org_admin_headers


async def test_0083_backfills_only_currently_proven_titles(client, user_headers):
    mentor, org = await _org_admin_headers(client)
    active_tid = UUID(await _create_team(client, mentor, org, "有效团队"))
    exited_tid = UUID(await _create_team(client, mentor, org, "退出团队"))
    public = UUID(await _seed_problem("公开题"))
    private = UUID(await _seed_problem("未授权私有题", visibility="private"))
    active = UUID(await _seed_problem("有效团队题", visibility="private"))
    revoked = UUID(await _seed_problem("已退出团队题", visibility="private"))
    ended = UUID(await _seed_problem("赛后授权题", visibility="private"))
    cancelled = UUID(await _seed_problem("取消报名题", visibility="private"))
    ongoing = UUID(await _seed_problem("进行中已报名题", visibility="private"))
    draft = UUID(await _seed_problem("无法证明邀请验题", status="draft", visibility="private"))
    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        uid = await db.scalar(select(User.id).where(User.email == "user@pigeonoj.dev"))
        admin = await db.scalar(select(User.id).where(User.email == "admin@pigeonoj.dev"))
        role_id = UUID("66666666-6666-6666-6666-666666666666")
        for team, pid, status in [(active_tid, active, "active"), (exited_tid, revoked, "exited")]:
            db.add_all([
                TeamMember(team_id=team, user_id=uid, status=status),
                # A stale role alone cannot establish access.
                UserRole(user_id=uid, role_id=role_id, scope="team", object_id=team),
                TeamProblemRef(team_id=team, problem_id=pid, referenced_by=admin),
            ])
        rows = {}
        for pid, registration, is_finished in [
            (ended, "registered", True), (cancelled, "cancelled", True), (ongoing, "registered", False),
        ]:
            contest = Contest(title="迁移比赛", contest_type="public", owner_id=admin, rule_type="ACM",
                              start_time=now - timedelta(hours=2),
                              end_time=now + timedelta(hours=-1 if is_finished else 1),
                              register_start_time=now - timedelta(hours=4),
                              register_end_time=now - timedelta(hours=3))
            db.add(contest)
            await db.flush()
            db.add_all([
                ContestProblem(contest_id=contest.id, problem_id=pid, letter="A"),
                ContestRegistration(contest_id=contest.id, user_id=uid, status=registration),
            ])
            rows[pid] = Submission(user_id=uid, problem_id=pid, language="cpp17", code="legacy",
                                   submit_type="contest", contest_id=contest.id, contest_phase="official",
                                   rule_type="ACM", status="accepted")
        for pid in (public, private, active, revoked, draft):
            rows[pid] = Submission(user_id=uid, problem_id=pid, language="cpp17", code="legacy", status="accepted")
        for pid, sub in rows.items():
            db.add_all([sub, UserProblemBookmark(user_id=uid, problem_id=pid)])
        await db.flush()
        migration = Path(__file__).resolve().parents[1] / "alembic/versions/0083_problem_title_snapshots.py"
        await db.execute(text(run_path(str(migration))["BACKFILL_TITLES"]))
        await db.commit()

    titles = {public: "公开题", active: "有效团队题", ended: "赛后授权题", ongoing: "进行中已报名题",
              private: None, revoked: None, cancelled: None, draft: None}
    async with SessionLocal() as db:
        subs = (await db.scalars(select(Submission).where(Submission.user_id == uid))).all()
        books = (await db.scalars(select(UserProblemBookmark).where(UserProblemBookmark.user_id == uid))).all()
        assert {s.problem_id: s.problem_title_snapshot for s in subs} == titles
        assert {b.problem_id: b.problem_title_snapshot for b in books} == titles
        assert all(s.code == "legacy" and s.status == "accepted" for s in subs)
        for pid in titles:
            problem = await db.get(Problem, pid)
            problem.title = "迁移后" + (titles[pid] or "不应泄漏的标题")
        await db.commit()

    records = (await client.get("/api/v1/users/me/submissions", headers=user_headers)).json()["data"]["items"]
    assert {UUID(s["problem_id"]): s["problem_title"] for s in records} == titles
