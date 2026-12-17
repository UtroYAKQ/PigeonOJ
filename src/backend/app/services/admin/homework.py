"""站点管理员作业只读查询。分配快照与在册成员的交集是三个视图的同一分母。"""
import csv
import io
import unicodedata
from datetime import timezone
from uuid import UUID

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import SubmissionStatus, TeamMemberStatus
from app.models.judge import Submission
from app.models.team import Homework, HomeworkMember, HomeworkProblem, Team, TeamMember
from app.models.user import User
from app.schemas.admin_homework import AdminHomeworkDetail, AdminHomeworkSummary
from app.utils.datetime import utcnow


def _roster(ids):
    return (select(HomeworkMember.homework_id, HomeworkMember.user_id)
            .join(Homework, Homework.id == HomeworkMember.homework_id)
            .join(TeamMember, and_(TeamMember.team_id == Homework.team_id,
                                   TeamMember.user_id == HomeworkMember.user_id,
                                   TeamMember.status == TeamMemberStatus.ACTIVE))
            .where(HomeworkMember.homework_id.in_(ids)))


def _progress(ids):
    """One row per eligible assignee, including those without any submission."""
    roster = _roster(ids).subquery()
    attempts = (select(
        Submission.homework_id, Submission.user_id,
        func.count(Submission.id).label("submission_count"),
        func.count(Submission.problem_id.distinct()).label("submitted_problems"),
        func.count(Submission.problem_id.distinct())
        .filter(Submission.status == SubmissionStatus.ACCEPTED).label("solved_problems"),
        func.bool_or(Submission.is_late).label("late"),
        func.max(Submission.created_at).label("last_submitted_at"),
    ).join(HomeworkProblem, and_(HomeworkProblem.homework_id == Submission.homework_id,
                                 HomeworkProblem.problem_id == Submission.problem_id))
     .where(Submission.homework_id.in_(ids))
     .group_by(Submission.homework_id, Submission.user_id).subquery())
    return (select(roster.c.homework_id, roster.c.user_id,
                   func.coalesce(attempts.c.submission_count, 0).label("submission_count"),
                   func.coalesce(attempts.c.submitted_problems, 0).label("submitted_problems"),
                   func.coalesce(attempts.c.solved_problems, 0).label("solved_problems"),
                   func.coalesce(attempts.c.late, False).label("late"), attempts.c.last_submitted_at)
            .outerjoin(attempts, and_(attempts.c.homework_id == roster.c.homework_id,
                                     attempts.c.user_id == roster.c.user_id)))


def _status(now):
    return case((Homework.starts_at > now, "upcoming"), (Homework.due_at <= now, "ended"),
                else_="active")


def _base(now):
    return select(Homework.id, Homework.title, Homework.team_id, Team.name.label("team_name"),
                  Homework.starts_at, Homework.due_at, Homework.allow_late, _status(now).label("status")
                  ).join(Team, Team.id == Homework.team_id)


def _students(hid):
    progress = _progress([hid]).subquery()
    return (select(progress.c.user_id, User.nickname, progress.c.submitted_problems,
                   progress.c.solved_problems, progress.c.submission_count, progress.c.late,
                   progress.c.last_submitted_at)
            .join(User, User.id == progress.c.user_id).order_by(User.nickname, User.id))


def _csv_label(value):
    # Spreadsheets may trim leading whitespace before recognizing a formula.
    normalized = unicodedata.normalize("NFKC", value)
    if normalized.startswith(("\t", "\r", "\n")) or normalized.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


class AdminHomeworkService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def _summaries(self, rows, schema=AdminHomeworkSummary):
        if not rows:
            return []
        ids = [r.id for r in rows]
        progress = _progress(ids).subquery()
        counts_by_hw = (select(HomeworkProblem.homework_id, func.count().label("total"))
                        .where(HomeworkProblem.homework_id.in_(ids))
                        .group_by(HomeworkProblem.homework_id).subquery())
        stats = await self.db.execute(select(
            Homework.id, func.coalesce(counts_by_hw.c.total, 0), func.count(progress.c.user_id),
            func.count().filter(progress.c.submission_count > 0),
            func.count().filter(and_(counts_by_hw.c.total > 0,
                                     progress.c.solved_problems == counts_by_hw.c.total)),
        ).select_from(Homework)
         .outerjoin(counts_by_hw, counts_by_hw.c.homework_id == Homework.id)
         .outerjoin(progress, progress.c.homework_id == Homework.id)
         .where(Homework.id.in_(ids)).group_by(Homework.id, counts_by_hw.c.total))
        by_id = {hid: (n, assigned, submitted, completed)
                 for hid, n, assigned, submitted, completed in stats}
        result = []
        for row in rows:
            n, assigned, submitted, completed = by_id.get(row.id, (0, 0, 0, 0))
            result.append(schema(**row._mapping, assigned_count=assigned, submitted_count=submitted,
                                 completed_count=completed, problem_count=n))
        return result

    async def list(self, page, page_size, keyword=None, team_id=None, status=None):
        now = utcnow()
        stmt = _base(now)
        if team_id:
            stmt = stmt.where(Homework.team_id == team_id)
        if keyword and (term := keyword.strip()):
            stmt = stmt.where(or_(Homework.title.icontains(term, autoescape=True),
                                 Team.name.icontains(term, autoescape=True)))
        if status:
            stmt = stmt.where(_status(now) == status)
        total = await self.db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = (await self.db.execute(stmt.order_by(Homework.created_at.desc(), Homework.id)
                                      .offset((page - 1) * page_size).limit(page_size))).all()
        return await self._summaries(rows), total

    async def detail(self, hid: UUID):
        row = (await self.db.execute(_base(utcnow()).add_columns(Homework.instructions)
                                     .where(Homework.id == hid))).one_or_none()
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "作业不存在", 404)
        return (await self._summaries([row], AdminHomeworkDetail))[0]

    async def _check(self, hid):
        if not await self.db.scalar(select(Homework.id).where(Homework.id == hid)):
            raise APIError(RESOURCE_NOT_FOUND, "作业不存在", 404)

    async def progress(self, hid, page, page_size):
        await self._check(hid)
        total = await self.db.scalar(select(func.count()).select_from(_roster([hid]).subquery()))
        rows = await self.db.execute(_students(hid).offset((page - 1) * page_size).limit(page_size))
        return rows.mappings().all(), total

    async def export(self, hid, lang):
        await self._check(hid)
        n = await self.db.scalar(select(func.count()).select_from(HomeworkProblem)
                                 .where(HomeworkProblem.homework_id == hid))
        en = lang == "en"
        fields = (["Student ID", "Nickname", "Problems", "Attempted", "Solved", "Submissions",
                   "Completion", "Has late submission", "Last submitted (UTC)"] if en else
                  ["学员 ID", "昵称", "总题数", "已尝试题数", "已通过题数", "提交次数",
                   "完成情况", "有补交", "最后提交时间（UTC）"])
        states = (("Not submitted", "Submitted, incomplete", "Completed") if en else
                  ("未提交", "已提交未完成", "已完成"))
        yes, no = ("Yes", "No") if en else ("是", "否")

        async def generate():
            buffer = io.StringIO(newline="")
            writer = csv.writer(buffer)
            buffer.write("\ufeff")
            writer.writerow(fields)
            yield buffer.getvalue()
            stream = await self.db.stream(_students(hid).execution_options(yield_per=256))
            try:
                async for chunk in stream.partitions(256):
                    buffer.seek(0)
                    buffer.truncate()
                    for row in chunk:
                        state = 2 if n and row.solved_problems == n else int(row.submission_count > 0)
                        writer.writerow([str(row.user_id), _csv_label(row.nickname), n,
                                         row.submitted_problems, row.solved_problems, row.submission_count,
                                         states[state], yes if row.late else no,
                                         row.last_submitted_at.astimezone(timezone.utc).isoformat()
                                         if row.last_submitted_at else ""])
                    yield buffer.getvalue()
            finally:
                await stream.close()

        return generate()
