"""个人错题本仓储。"""
from __future__ import annotations
import uuid
from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession
from app.access.filters import ProblemVisibilityFilter
from app.enums import ProblemStatus, ProblemVisibility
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
        visible: ProblemVisibilityFilter,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Row], int]:
        """错题本分页：可见性、关键字与收藏时间排序全部下推数据库。

        口径与题库详情一致：admin 全见；普通用户见 public / 本人创建 / 所在组织题；
        仅返回已发布题目。避免先加载全部收藏再在 Python 过滤分页。
        """
        conditions = [
            UserProblemBookmark.user_id == user_id,
            Problem.status == ProblemStatus.PUBLISHED,
        ]
        if not visible.see_all:
            current = or_(
                Problem.visibility == ProblemVisibility.PUBLIC,
                Problem.owner_id == user_id,
            )
            if visible.org_ids:
                current = or_(current, Problem.org_id.in_(visible.org_ids))
            conditions.append(current)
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
