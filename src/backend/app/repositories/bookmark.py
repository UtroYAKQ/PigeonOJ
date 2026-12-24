"""个人错题本仓储。"""
from __future__ import annotations
import uuid
from sqlalchemy import case, delete, func, select, true
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession

from app.access.filters import PracticeEligibilityFilter
from app.models.problem import Problem, UserProblemBookmark
from app.repositories.problem import PROBLEM_LIST_COLUMNS
from app.repositories.problem_access import practice_predicates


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
            .values(
                user_id=user_id, problem_id=problem_id,
                problem_title_snapshot=select(Problem.title).where(Problem.id == problem_id).scalar_subquery(),
            )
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
        criteria: PracticeEligibilityFilter,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Row], int]:
        """保留失去权限的收藏，按收藏时间分页。"""
        conditions = [UserProblemBookmark.user_id == user_id]
        predicates = practice_predicates(criteria)
        escaped = (keyword or "").strip()
        if escaped:
            escaped = escaped.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions.append(predicates.eligible)
            conditions.append(Problem.title.ilike(f"%{escaped}%", escape="\\"))
        total = (
            await self.db.scalar(
                select(func.count())
                .select_from(Problem)
                .join(UserProblemBookmark, UserProblemBookmark.problem_id == Problem.id)
                .where(*conditions)
            )
        ) or 0
        practicable = true() if escaped else predicates.eligible
        # 锁定行只投影收藏时题名快照；搜索仍使用既有当前授权条件。
        columns = [
            case((practicable, Problem.title), else_=UserProblemBookmark.problem_title_snapshot).label("title")
            if column is Problem.title else column
            for column in PROBLEM_LIST_COLUMNS
        ]
        rows = (
            await self.db.execute(
                select(*columns, practicable.label("practicable"))
                .join(UserProblemBookmark, UserProblemBookmark.problem_id == Problem.id)
                .where(*conditions)
                .order_by(UserProblemBookmark.created_at.desc(), UserProblemBookmark.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return list(rows), int(total)
