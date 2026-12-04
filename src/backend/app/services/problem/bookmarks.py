"""个人错题本：收藏状态与列表装配。"""
from __future__ import annotations

import uuid

from app.enums import ProblemStatus, ProblemVisibility, RoleCode
from app.models.problem import Problem
from app.schemas.problem import ProblemSummary


class ProblemBookmarkCases:
    async def list_bookmarks_page(
        self,
        user: object,
        *,
        keyword: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[ProblemSummary], int]:
        """个人中心「错题本」列表：仅返回当前账号仍可见（未归档、有权访问）的收藏题。

        可见性口径与题库详情一致：admin 全见；普通用户见 public / 本人创建 /
        所在组织的组织题。收藏不复制题面，摘要回源并补计数 / 作答状态 / 标签。
        """
        user_id = getattr(user, "id", None)
        if user_id is None:
            return [], 0
        see_all = await self._is_site_admin(user)
        org_ids: list[uuid.UUID] = []
        if not see_all:
            org_ids = await self._org_roles.org_ids_with_roles(
                user_id, {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER}
            )
        rows = await self.bookmarks.list_with_problem(user_id)
        kw = (keyword or "").strip().lower()
        visible: list[Problem] = []
        for problem, _created in rows:
            if problem.status != ProblemStatus.PUBLISHED:
                continue
            if not self._bookmark_viewable(problem, user_id, see_all, org_ids):
                continue
            if kw and kw not in (problem.title or "").lower():
                continue
            visible.append(problem)
        total = len(visible)
        start = (page - 1) * page_size
        slice_rows = visible[start : start + page_size]
        items = [ProblemSummary.model_validate(problem) for problem in slice_rows]
        await self.attach_counters(items)
        await self.attach_solve_status(items, user)
        await self.attach_tags(items)
        return items, total

    @staticmethod
    def _bookmark_viewable(
        problem: Problem,
        user_id: uuid.UUID,
        see_all: bool,
        org_ids: list[uuid.UUID],
    ) -> bool:
        if see_all:
            return True
        if problem.visibility == ProblemVisibility.PUBLIC:
            return True
        if problem.owner_id == user_id:
            return True
        return problem.org_id is not None and problem.org_id in org_ids

    async def get_bookmark_status(self, user: object | None, problem_id: uuid.UUID) -> bool:
        user_id = getattr(user, "id", None)
        if user_id is None:
            return False
        return await self.bookmarks.exists(user_id, problem_id)

    async def add_bookmark(self, user: object, problem_id: uuid.UUID) -> None:
        """收藏到错题本：先过题目可见性门（不可见 403 / 不存在 404），再幂等写入。"""
        await self.get_detail(problem_id, user)
        await self.bookmarks.add(user.id, problem_id)

    async def remove_bookmark(self, user: object, problem_id: uuid.UUID) -> None:
        user_id = getattr(user, "id", None)
        if user_id is None:
            return
        await self.bookmarks.remove(user_id, problem_id)