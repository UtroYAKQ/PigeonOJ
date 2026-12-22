"""个人错题本仓储。"""
from __future__ import annotations
import uuid
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.team import Team, TeamMember, TeamProblemRef
from app.enums import TeamStatus, TeamMemberStatus
from app.models.problem import (
    Problem,
    UserProblemBookmark,
)
from app.repositories.problem import PROBLEM_LIST_COLUMNS

class BookmarkRepository:
    """错题本收藏数据访问（user_problem_bookmarks）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def exists(self, user_id: uuid.UUID, problem_id: uuid.UUID) -> bool:
        row = await self.db.scalar(
            select(UserProblemBookmark.id).where(
                UserProblemBookmark.user_id == user_id,
                UserProblemBookmark.problem_id == problem_id,
            )
        )
        return row is not None

    async def add(self, user_id: uuid.UUID, problem_id: uuid.UUID) -> None:
        """收藏（幂等）：唯一约束冲突时忽略，保证重复收藏不报错。"""
        stmt = (
            pg_insert(UserProblemBookmark)
            .values(user_id=user_id, problem_id=problem_id)
            .on_conflict_do_nothing(index_elements=["user_id", "problem_id"])
        )
        await self.db.execute(stmt)
        await self.db.flush()

    async def remove(self, user_id: uuid.UUID, problem_id: uuid.UUID) -> None:
        """取消收藏（幂等）：不存在也无副作用。"""
        await self.db.execute(
            delete(UserProblemBookmark).where(
                UserProblemBookmark.user_id == user_id,
                UserProblemBookmark.problem_id == problem_id,
            )
        )
        await self.db.flush()

    async def list_page(
        self,
        user_id: uuid.UUID,
        *,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Row], int]:
        """保留失去权限的收藏，按收藏时间分页。"""
        conditions = [UserProblemBookmark.user_id == user_id]
        escaped = (keyword or "").strip()
        if escaped:
            escaped = escaped.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions.append(Problem.title.ilike(f"%{escaped}%", escape="\\"))
        total = (
            await self.db.scalar(
                select(func.count())
                .select_from(Problem)
                .join(UserProblemBookmark, UserProblemBookmark.problem_id == Problem.id)
                .where(*conditions)
            )
        ) or 0
        rows = (
            await self.db.execute(
                select(*PROBLEM_LIST_COLUMNS)
                .join(UserProblemBookmark, UserProblemBookmark.problem_id == Problem.id)
                .where(*conditions)
                .order_by(UserProblemBookmark.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return list(rows), int(total)

    async def practice_candidates(self, user_id: uuid.UUID, ids: set[uuid.UUID]):
        """只读取授权字段和当前在册团队对这些题目的引用。"""
        problems = (await self.db.execute(
            select(Problem.id, Problem.status, Problem.visibility, Problem.owner_id, Problem.org_id)
            .where(Problem.id.in_(ids))
        )).all()
        refs = (await self.db.execute(
            select(TeamProblemRef.problem_id, Team.id)
            .select_from(TeamProblemRef)
            .join(Team, Team.id == TeamProblemRef.team_id)
            .join(TeamMember, TeamMember.team_id == Team.id)
            .join(Problem, Problem.id == TeamProblemRef.problem_id)
            .where(
                TeamProblemRef.problem_id.in_(ids), TeamMember.user_id == user_id,
                Team.status == TeamStatus.ACTIVE, TeamMember.status == TeamMemberStatus.ACTIVE,
                Team.org_id == Problem.org_id,
            )
            .order_by(TeamMember.joined_at, Team.id)
        )).all()
        return problems, refs
