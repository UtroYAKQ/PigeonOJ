"""作业成绩按在册名单排名和分页，仅返回当页的分题成绩。"""
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import SubmissionStatus, TeamMemberStatus
from app.models.judge import Submission
from app.models.org import Organization
from app.models.problem import Problem
from app.models.team import Homework, HomeworkMember, HomeworkProblem, Team, TeamMember
from app.models.user import User


class HomeworkRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    @staticmethod
    def _admin_rows():
        problem_count = (
            select(func.count()).select_from(HomeworkProblem)
            .where(HomeworkProblem.homework_id == Homework.id)
            .correlate(Homework).scalar_subquery()
        )
        member_count = (
            select(func.count()).select_from(HomeworkMember)
            .join(TeamMember, TeamMember.user_id == HomeworkMember.user_id)
            .where(HomeworkMember.homework_id == Homework.id, TeamMember.team_id == Homework.team_id,
                   TeamMember.status == TeamMemberStatus.ACTIVE)
            .correlate(Homework).scalar_subquery()
        )
        return (
            select(
                Homework.id, Homework.title, Homework.team_id, Team.name.label("team_name"),
                Team.status.label("team_status"), Organization.name.label("org_name"),
                User.nickname.label("creator_nickname"), Homework.starts_at, Homework.due_at,
                Homework.allow_late, Homework.show_editorial,
                problem_count.label("problem_count"), member_count.label("member_count"),
            )
            .select_from(Homework)
            .join(Team, Team.id == Homework.team_id)
            .outerjoin(Organization, Organization.id == Team.org_id)
            .join(User, User.id == Homework.creator_id)
        )

    async def admin_page(self, *, page, page_size, keyword, status, allow_late, now):
        stmt = self._admin_rows()
        if keyword and keyword.strip():
            stmt = stmt.where(or_(*(
                field.icontains(keyword.strip(), autoescape=True)
                for field in (Homework.title, Team.name, Organization.name, User.nickname)
            )))
        if status == "scheduled":
            stmt = stmt.where(Homework.starts_at > now)
        elif status == "running":
            stmt = stmt.where(Homework.starts_at <= now, Homework.due_at > now)
        elif status == "closed":
            stmt = stmt.where(Homework.due_at <= now)
        if allow_late is not None:
            stmt = stmt.where(Homework.allow_late == allow_late)
        total = await self.db.scalar(stmt.with_only_columns(func.count(), maintain_column_froms=True))
        rows = await self.db.execute(
            stmt.order_by(Homework.created_at.desc(), Homework.id)
            .offset((page - 1) * page_size).limit(page_size)
        )
        return rows.all(), int(total or 0)

    async def admin_detail(self, homework_id: UUID):
        stmt = self._admin_rows().add_columns(Homework.instructions).where(Homework.id == homework_id)
        return (await self.db.execute(stmt)).first()

    async def admin_problems(self, homework_id: UUID):
        rows = await self.db.execute(
            select(Problem.id, Problem.title, Problem.org_id)
            .join(HomeworkProblem, HomeworkProblem.problem_id == Problem.id)
            .where(HomeworkProblem.homework_id == homework_id)
            .order_by(HomeworkProblem.position)
        )
        return rows.all()

    async def for_update(self, homework_id: UUID):
        stmt = (
            select(Homework, Team.status).join(Team, Team.id == Homework.team_id)
            .where(Homework.id == homework_id).with_for_update()
        )
        return (await self.db.execute(stmt)).first()

    def _members(self, team_id: UUID, homework_id: UUID):
        return (
            select(User.id, User.nickname)
            .join(HomeworkMember, HomeworkMember.user_id == User.id)
            .join(TeamMember, TeamMember.user_id == User.id)
            .where(
                HomeworkMember.homework_id == homework_id,
                TeamMember.team_id == team_id,
                TeamMember.status == TeamMemberStatus.ACTIVE,
            )
        )

    async def member_count(self, team_id: UUID, homework_id: UUID) -> int:
        stmt = self._members(team_id, homework_id)
        return int(await self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)

    async def member_page(
        self, team_id: UUID, homework_id: UUID, page: int, page_size: int, keyword: str | None,
    ) -> tuple[list[tuple[UUID, str, int]], int]:
        members = self._members(team_id, homework_id)
        best = (
            select(Submission.user_id, func.max(Submission.score).label("score"))
            .where(Submission.homework_id == homework_id)
            .group_by(Submission.user_id, Submission.problem_id)
            .subquery()
        )
        totals = (
            select(best.c.user_id, func.sum(best.c.score).label("score"))
            .group_by(best.c.user_id)
            .subquery()
        )
        # 搜索仅过滤已排名的结果，保留该成员在全班的名次。
        ranked = (
            members.outerjoin(totals, totals.c.user_id == User.id)
            .add_columns(func.rank().over(order_by=func.coalesce(totals.c.score, 0).desc()).label("rank"))
            .subquery()
        )
        stmt = select(ranked.c.id, ranked.c.nickname, ranked.c.rank)
        if keyword and keyword.strip():
            members = members.where(User.nickname.icontains(keyword.strip(), autoescape=True))
            stmt = stmt.where(ranked.c.nickname.icontains(keyword.strip(), autoescape=True))
        total = await self.db.scalar(select(func.count()).select_from(members.subquery()))
        rows = await self.db.execute(
            stmt.order_by(ranked.c.rank, ranked.c.nickname, ranked.c.id)
            .offset((page - 1) * page_size).limit(page_size)
        )
        return [(uid, nickname, rank) for uid, nickname, rank in rows], int(total or 0)

    async def scores(self, homework_id: UUID, user_ids: list[UUID]):
        if not user_ids:
            return []
        rows = await self.db.execute(
            select(
                Submission.user_id, Submission.problem_id, func.max(Submission.score),
                func.bool_or(Submission.status == SubmissionStatus.ACCEPTED),
                func.bool_or(Submission.is_late),
            )
            .where(Submission.homework_id == homework_id, Submission.user_id.in_(user_ids))
            .group_by(Submission.user_id, Submission.problem_id)
        )
        return rows.all()
