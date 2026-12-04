"""题单域查询：题单中心、管理列表、详情与团队详情。"""
from __future__ import annotations
import uuid
from app.core.exceptions import APIError, AUTH_NOT_LOGGED_IN
from app.models.problem_set import ProblemSet
from app.models.user import User
from app.repositories.problem_set import to_summary
from app.schemas.problem_set import (
    ProblemSetDetail,
    ProblemSetItemOut,
    ProblemSetSummary,
)

class ProblemSetQueryCases:

    async def list_center(
        self, *, page: int, page_size: int, keyword: str | None,
        viewer: User | None = None, mine: bool = False,
    ) -> tuple[list[ProblemSetSummary], int]:
        """题单中心：仅公开且未下线的全站题单；mine=true（须登录）改为仅本人未下线题单（含私有）。"""
        if mine and viewer is None:
            raise APIError(AUTH_NOT_LOGGED_IN, "查看我的题单需要登录", 401)
        rows, total = await self.repo.list_public(
            page=page, page_size=page_size, keyword=keyword,
            viewer_id=getattr(viewer, "id", None), mine=mine,
        )
        counts = await self.repo.count_items([row.id for row in rows])
        return [to_summary(row, counts.get(row.id, 0)) for row in rows], total

    async def list_manage(
        self, *, user: User, page: int, page_size: int, keyword: str | None,
        status: str | None, ownership: str | None = None,
    ) -> tuple[list[ProblemSetSummary], int]:
        """管理视图：admin 全量题单（单一所有权模型），含私有与已下线；
        ownership 过滤来源（solo=全站题单 / team=团队题单）。"""
        owner_id = None if await self._is_site_admin(user) else user.id
        rows, total = await self.repo.list_all(
            page=page, page_size=page_size, keyword=keyword, status=status,
            owner_id=owner_id, ownership=ownership,
        )
        counts = await self.repo.count_items([row.id for row in rows])
        return [to_summary(row, counts.get(row.id, 0)) for row in rows], total

    async def get_detail(self, set_id: uuid.UUID, viewer: User | None) -> ProblemSetDetail:
        """题单详情：匿名可看公开题单；条目按 sort_order 展示；登录请求带 per-user 作答状态。"""
        problem_set = await self._get_visible(set_id, viewer)
        return await self.get_detail_for_team(problem_set, viewer)

    async def get_detail_for_team(
        self, problem_set: ProblemSet, viewer: User | None
    ) -> ProblemSetDetail:
        """团队题单详情装配（团队空间端点复用；可见性 / 归属门由团队门面前置完成）：
        条目按 sort_order 展示、登录请求带 per-user 作答状态、can_manage=团队管理。"""
        rows = await self.repo.list_items_with_problem(problem_set.id)
        solved_map = (
            await self.problems.solve_status_map(
                viewer.id, [problem.id for _, problem in rows]
            )
            if viewer is not None and rows
            else {}
        )
        owner = await self.db.get(User, problem_set.owner_id)
        return ProblemSetDetail(
            **to_summary(problem_set, len(rows)).model_dump(),
            items=[
                ProblemSetItemOut(
                    problem_id=problem.id,
                    title=problem.title,
                    difficulty=problem.difficulty,
                    time_limit_ms=problem.time_limit_ms,
                    memory_limit_mb=problem.memory_limit_mb,
                    sort_order=item.sort_order,
                    solved=solved_map.get(problem.id),
                )
                for item, problem in rows
            ],
            can_manage=await self._can_manage(viewer, problem_set),
            owner_name=owner.nickname if owner else "",
        )
