"""题单域写：创建、编辑、题目编排与下线。"""
from __future__ import annotations
import uuid
from app.core.exceptions import APIError, AUTH_FORBIDDEN, PARAM_FORMAT_INVALID, RESOURCE_DUPLICATE
from app.enums import ProblemSetStatus, ProblemSetVisibility
from app.models.problem_set import ProblemSet, ProblemSetItem
from app.models.user import User
from app.repositories.problem_set import to_summary
from app.schemas.problem_set import (
    ProblemSetCreate,
    ProblemSetItemsUpdate,
    ProblemSetSummary,
    ProblemSetUpdate,
)

class ProblemSetCrudCases:

    async def create(self, user: User, body: ProblemSetCreate) -> ProblemSetSummary:
        """创建题单：全站题单（team_id 为空）由 admin 创建（角色门，创建后按所有权管理）。"""
        if not await self._is_site_admin(user):
            raise APIError(AUTH_FORBIDDEN, "无权限：需要管理角色", 403)
        problem_set = await self.repo.create(
            ProblemSet(
                title=body.title.strip(),
                description=body.description,
                owner_id=user.id,
                visibility=body.visibility,
                status=ProblemSetStatus.ACTIVE,
            )
        )
        return to_summary(problem_set, 0)

    async def update(self, set_id: uuid.UUID, user: User, body: ProblemSetUpdate) -> ProblemSetSummary:
        """编辑题单元信息（title / description / visibility 缺省不动）。"""
        problem_set = await self.require_manage(set_id, user)
        if body.title is not None:
            problem_set.title = body.title.strip()
        if body.description is not None:
            problem_set.description = body.description
        if body.visibility is not None and body.visibility != problem_set.visibility:
            if problem_set.team_id is not None:
                raise APIError(PARAM_FORMAT_INVALID, "团队题单可见性不可修改", 400)
            if body.visibility not in (
                ProblemSetVisibility.PUBLIC,
                ProblemSetVisibility.PRIVATE,
            ):
                raise APIError(PARAM_FORMAT_INVALID, "团队题单随 teams 模块开放", 400)
            problem_set.visibility = body.visibility
        await self.db.flush()
        count = await self.repo.count_items([problem_set.id])
        return to_summary(problem_set, count.get(problem_set.id, 0))

    async def replace_items(
        self, set_id: uuid.UUID, user: User, body: ProblemSetItemsUpdate
    ) -> None:
        """全量替换题单内题目：题目须为已发布，且（全站公开 或 创建者本人的私有题；
        admin 同权）；团队题单额外放开本团队题目；同一题单内不得重复。"""
        problem_set = await self.require_manage(set_id, user)

        seen: set[uuid.UUID] = set()
        for item in body.items:
            if item.problem_id in seen:
                raise APIError(RESOURCE_DUPLICATE, "题目在题单中重复", 409)
            seen.add(item.problem_id)

        see_all = await self._is_site_admin(user)
        found = {
            problem.id: problem
            for problem in await self.repo.list_accessible_problems(
                list(seen), viewer_id=user.id, see_all=see_all,
                team_id=problem_set.team_id,
            )
        }
        missing = seen - set(found)
        if missing:
            raise APIError(PARAM_FORMAT_INVALID, "题目未发布或不可见，不可加入题单", 400)

        rows = [
            ProblemSetItem(
                problem_set_id=problem_set.id,
                problem_id=item.problem_id,
                sort_order=item.sort_order,
                added_by=user.id,
            )
            for item in body.items
        ]
        await self.repo.replace_items(problem_set.id, rows, user.id)

    async def archive(self, set_id: uuid.UUID, user: User) -> ProblemSetSummary:
        """下线题单：status='archived'，退出题单中心；不做物理删除。"""
        problem_set = await self.require_manage(set_id, user)
        problem_set.status = ProblemSetStatus.ARCHIVED
        await self.db.flush()
        count = await self.repo.count_items([problem_set.id])
        return to_summary(problem_set, count.get(problem_set.id, 0))
