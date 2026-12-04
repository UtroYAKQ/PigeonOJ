"""个人错题本仓储。"""
from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.problem import (
    Problem,
    UserProblemBookmark,
)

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

    async def list_with_problem(self, user_id: uuid.UUID) -> list[tuple[Problem, datetime]]:
        """返回用户收藏的 (题目, 收藏时间)，按收藏时间倒序；可见性由服务层再过滤。"""
        rows = await self.db.execute(
            select(Problem, UserProblemBookmark.created_at)
            .join(UserProblemBookmark, UserProblemBookmark.problem_id == Problem.id)
            .where(UserProblemBookmark.user_id == user_id)
            .order_by(UserProblemBookmark.created_at.desc())
        )
        return [(problem, created) for problem, created in rows.all()]
