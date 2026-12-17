"""社区仓储：Solution / Comment / PlazaPost 数据访问（纯 CRUD，docs/contracts.md §11）。"""
from __future__ import annotations

import uuid

from sqlalchemy import exists, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.enums import (
    PlazaPostStatus,
    CommentTargetType,
    ProblemStatus,
    ProblemVisibility,
    SolutionStatus,
)
from app.models.community import PlazaPost, Comment, Solution
from app.models.problem import Problem


class SolutionRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, solution_id: uuid.UUID) -> Solution | None:
        return await self.db.get(Solution, solution_id)

    async def get_by_ids(self, solution_ids: list[uuid.UUID]) -> list[Solution]:
        """批量读取题解行（举报摘要回填用）。"""
        if not solution_ids:
            return []
        stmt = select(Solution).where(Solution.id.in_(solution_ids))
        return list((await self.db.execute(stmt)).scalars().all())

    async def create(self, solution: Solution) -> Solution:
        self.db.add(solution)
        await self.db.flush()
        return solution

    async def _page(
        self, conditions: list, page: int, page_size: int
    ) -> tuple[list[Solution], int]:
        count_stmt = select(func.count()).select_from(Solution).where(*conditions)
        total = (await self.db.execute(count_stmt)).scalar_one()
        stmt = (
            select(Solution)
            .where(*conditions)
            .order_by(Solution.updated_at.desc(), Solution.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = list((await self.db.execute(stmt)).scalars().all())
        return rows, int(total)

    async def list_for_problem(
        self,
        problem_id: uuid.UUID,
        page: int,
        page_size: int,
        keyword: str | None,
        author_id: uuid.UUID | None = None,
    ) -> tuple[list[Solution], int]:
        """题解分享列表：缺省仅 published；author_id 非空为「我的题解」（本人全状态）。"""
        conditions: list = [Solution.problem_id == problem_id]
        if author_id is not None:
            conditions.append(Solution.user_id == author_id)
        else:
            conditions.append(Solution.status == SolutionStatus.PUBLISHED)
        if keyword:
            conditions.append(Solution.title.ilike(f"%{keyword}%"))
        return await self._page(conditions, page, page_size)

    async def list_by_author(
        self, author_id: uuid.UUID, page: int, page_size: int
    ) -> tuple[list[Solution], int]:
        """某作者的公开题解（对外主页用）。

        仅 published 且题目为全站公开（visibility=public）、已发布（status=published）：
        组织题 / 私有题 / 草稿题 / 已归档题的题解都属于题目门控范围，不出现在公开主页。
        """
        conditions = [
            Solution.user_id == author_id,
            Solution.status == SolutionStatus.PUBLISHED,
            Problem.visibility == ProblemVisibility.PUBLIC,
            Problem.status == ProblemStatus.PUBLISHED,
        ]
        count_stmt = (
            select(func.count())
            .select_from(Solution)
            .join(Problem, Problem.id == Solution.problem_id)
            .where(*conditions)
        )
        total = (await self.db.execute(count_stmt)).scalar_one()
        stmt = (
            select(Solution)
            .join(Problem, Problem.id == Solution.problem_id)
            .where(*conditions)
            .order_by(Solution.created_at.desc(), Solution.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = list((await self.db.execute(stmt)).scalars().all())
        return rows, int(total)

    async def list_admin(
        self,
        page: int,
        page_size: int,
        status: str | None,
        keyword: str | None,
        problem_id: uuid.UUID | None,
    ) -> tuple[list[Solution], int]:
        conditions: list = []
        if status:
            conditions.append(Solution.status == status)
        if problem_id is not None:
            conditions.append(Solution.problem_id == problem_id)
        if keyword:
            conditions.append(
                or_(Solution.title.ilike(f"%{keyword}%"), Solution.content.ilike(f"%{keyword}%"))
            )
        return await self._page(conditions, page, page_size)

    async def count_comments(self, solution_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """题解未删评论总数（一级 + 回复；docs/contracts.md §11 列表聚合口径）。"""
        if not solution_ids:
            return {}
        stmt = (
            select(Comment.target_id, func.count())
            .where(
                Comment.target_type == CommentTargetType.SOLUTION,
                Comment.target_id.in_(solution_ids),
                Comment.is_deleted.is_(False),
            )
            .group_by(Comment.target_id)
        )
        return {row[0]: int(row[1]) for row in (await self.db.execute(stmt)).all()}


class CommentRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, comment_id: uuid.UUID) -> Comment | None:
        return await self.db.get(Comment, comment_id)

    async def get_by_ids(self, comment_ids: list[uuid.UUID]) -> list[Comment]:
        """批量读取评论行（举报摘要回填用）。"""
        if not comment_ids:
            return []
        stmt = select(Comment).where(Comment.id.in_(comment_ids))
        return list((await self.db.execute(stmt)).scalars().all())

    async def create(self, comment: Comment) -> Comment:
        self.db.add(comment)
        await self.db.flush()
        return comment

    @staticmethod
    def _ordered(stmt):
        return stmt.order_by(Comment.created_at.asc(), Comment.id.asc())

    async def list_top(
        self,
        target_type: str,
        target_id: uuid.UUID,
        page: int,
        page_size: int,
        include_deleted: bool = False,
        focus: Comment | None = None,
    ) -> tuple[list[Comment], int]:
        """一级评论分页（升序）。

        公开口径：软删行保留为占位（存在未删回复时），否则整行隐藏——
        由「存在未删回复」的相关 exists 子查询表达。
        """
        conditions: list = [
            Comment.target_type == target_type,
            Comment.target_id == target_id,
            Comment.parent_id.is_(None),
        ]
        if not include_deleted:
            reply = aliased(Comment)
            conditions.append(
                or_(
                    Comment.is_deleted.is_(False),
                    exists(
                        select(1).where(
                            reply.parent_id == Comment.id, reply.is_deleted.is_(False)
                        )
                    ),
                )
            )
        count_stmt = select(func.count()).select_from(Comment).where(*conditions)
        total = (await self.db.execute(count_stmt)).scalar_one()
        offset = (page - 1) * page_size
        limit = page_size
        pinned: list[Comment] = []
        if focus is not None:
            conditions.append(Comment.id != focus.id)
            if page == 1:
                pinned = [focus]
                limit -= 1
            else:
                offset -= 1
        stmt = self._ordered(select(Comment).where(*conditions)).offset(offset).limit(limit)
        rows = list((await self.db.execute(stmt)).scalars().all()) if limit else []
        return pinned + rows, int(total)

    async def list_replies(
        self,
        parent_id: uuid.UUID,
        page: int,
        page_size: int,
        include_deleted: bool = False,
    ) -> tuple[list[Comment], int]:
        """指定一级评论的回复分页（升序；admin include_deleted 含软删行）。"""
        conditions: list = [Comment.parent_id == parent_id]
        if not include_deleted:
            conditions.append(Comment.is_deleted.is_(False))
        count_stmt = select(func.count()).select_from(Comment).where(*conditions)
        total = (await self.db.execute(count_stmt)).scalar_one()
        stmt = self._ordered(select(Comment).where(*conditions)).offset(
            (page - 1) * page_size
        ).limit(page_size)
        rows = list((await self.db.execute(stmt)).scalars().all())
        return rows, int(total)

    async def replies_for_parents(
        self, parent_ids: list[uuid.UUID], limit: int, include_deleted: bool = False
    ) -> dict[uuid.UUID, list[Comment]]:
        """每个一级评论只查询前 limit 条回复，避免将全部回复载入内存。"""
        if not parent_ids:
            return {}
        parent = aliased(Comment)
        rows = select(Comment).where(Comment.parent_id == parent.id)
        if not include_deleted:
            rows = rows.where(Comment.is_deleted.is_(False))
        preview = self._ordered(rows).limit(limit).lateral()
        stmt = (
            select(aliased(Comment, preview))
            .select_from(parent)
            .join(preview, true())
            .where(parent.id.in_(parent_ids))
            .order_by(preview.c.created_at, preview.c.id)
        )
        grouped: dict[uuid.UUID, list[Comment]] = {}
        for row in (await self.db.execute(stmt)).scalars().all():
            grouped.setdefault(row.parent_id, []).append(row)
        return grouped

    async def count_replies(self, parent_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """一级评论的未删回复数（软删占位行的 reply_count 同口径）。"""
        if not parent_ids:
            return {}
        stmt = (
            select(Comment.parent_id, func.count())
            .where(Comment.parent_id.in_(parent_ids), Comment.is_deleted.is_(False))
            .group_by(Comment.parent_id)
        )
        return {row[0]: int(row[1]) for row in (await self.db.execute(stmt)).all()}


class PlazaPostRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, share_id: uuid.UUID) -> PlazaPost | None:
        return await self.db.get(PlazaPost, share_id)

    async def get_by_ids(self, share_ids: list[uuid.UUID]) -> list[PlazaPost]:
        """批量读取分享行（举报摘要回填用）。"""
        if not share_ids:
            return []
        stmt = select(PlazaPost).where(PlazaPost.id.in_(share_ids))
        return list((await self.db.execute(stmt)).scalars().all())

    async def create(self, share: PlazaPost) -> PlazaPost:
        self.db.add(share)
        await self.db.flush()
        return share

    async def _page(
        self, conditions: list, page: int, page_size: int
    ) -> tuple[list[PlazaPost], int]:
        count_stmt = select(func.count()).select_from(PlazaPost).where(*conditions)
        total = (await self.db.execute(count_stmt)).scalar_one()
        stmt = (
            select(PlazaPost)
            .where(*conditions)
            .order_by(PlazaPost.created_at.desc(), PlazaPost.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = list((await self.db.execute(stmt)).scalars().all())
        return rows, int(total)

    async def list_public(
        self,
        page: int,
        page_size: int,
        keyword: str | None,
        author_id: uuid.UUID | None = None,
    ) -> tuple[list[PlazaPost], int]:
        """广场列表：缺省仅 published；author_id 非空为「我的分享」（本人全状态）。"""
        conditions: list = []
        if author_id is not None:
            conditions.append(PlazaPost.user_id == author_id)
        else:
            conditions.append(PlazaPost.status == PlazaPostStatus.PUBLISHED)
        if keyword:
            conditions.append(
                or_(
                    PlazaPost.title.ilike(f"%{keyword}%"),
                    PlazaPost.description.ilike(f"%{keyword}%"),
                )
            )
        return await self._page(conditions, page, page_size)

    async def list_by_author(
        self, author_id: uuid.UUID, page: int, page_size: int
    ) -> tuple[list[PlazaPost], int]:
        """某作者已发布的广场内容（对外主页用；removed 不展示）。"""
        conditions = [
            PlazaPost.user_id == author_id,
            PlazaPost.status == PlazaPostStatus.PUBLISHED,
        ]
        return await self._page(conditions, page, page_size)

    async def list_admin(
        self,
        page: int,
        page_size: int,
        status: str | None,
        keyword: str | None,
    ) -> tuple[list[PlazaPost], int]:
        conditions: list = []
        if status:
            conditions.append(PlazaPost.status == status)
        if keyword:
            conditions.append(
                or_(
                    PlazaPost.title.ilike(f"%{keyword}%"),
                    PlazaPost.description.ilike(f"%{keyword}%"),
                )
            )
        return await self._page(conditions, page, page_size)
