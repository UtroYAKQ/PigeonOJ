"""题单域写：创建、编辑、题目编排与下线。"""
from __future__ import annotations
import uuid
from app.core.exceptions import (
    APIError,
    PARAM_FORMAT_INVALID,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
)
from app.access import require_org_role
from app.enums import RoleLevel, ProblemSetStatus, ProblemSetVisibility
from app.models.problem_set import ProblemSet, ProblemSetItem
from app.models.user import User
from app.repositories.problem_set import to_summary
from app.schemas.problem_set import (
    OrgProblemSetCreate,
    ProblemSetCreate,
    ProblemSetItemsArrange,
    ProblemSetItemsUpdate,
    ProblemSetSummary,
    ProblemSetUpdate,
)
from app.services.problem_set.arrange import apply_page_arrange

class ProblemSetCrudCases:

    async def create(self, user: User, body: ProblemSetCreate) -> ProblemSetSummary:
        """创建全站题单（team_id / org_id 为空，站点 admin）。"""
        await self.require_site_admin(user)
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

    async def create_for_org(
        self, user: User, org_id: uuid.UUID, body: OrgProblemSetCreate
    ) -> ProblemSetSummary:
        """创建组织预设题单（org_admin；站点 admin 同权）：可见性恒 org_visible。"""
        await require_org_role(await self._actor_for(user), org_id, level=RoleLevel.ADMIN)
        problem_set = await self.repo.create(
            ProblemSet(
                title=body.title.strip(),
                description=body.description,
                owner_id=user.id,
                org_id=org_id,
                visibility=ProblemSetVisibility.ORG_VISIBLE,
                status=ProblemSetStatus.ACTIVE,
            )
        )
        return to_summary(problem_set, 0)

    async def update(self, set_id: uuid.UUID, user: User, body: ProblemSetUpdate) -> ProblemSetSummary:
        """编辑题单元信息（title / description / visibility 缺省不动）。"""
        problem_set = await self.require_manage(user, set_id)
        if body.title is not None:
            problem_set.title = body.title.strip()
        if body.description is not None:
            problem_set.description = body.description
        if body.visibility is not None and body.visibility != problem_set.visibility:
            if problem_set.team_id is not None:
                raise APIError(PARAM_FORMAT_INVALID, "团队题单可见性不可修改", 400)
            if problem_set.org_id is not None:
                raise APIError(PARAM_FORMAT_INVALID, "组织题单可见性不可修改", 400)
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
        problem_set = await self.require_manage(user, set_id)

        seen: set[uuid.UUID] = set()
        for item in body.items:
            if item.problem_id in seen:
                raise APIError(RESOURCE_DUPLICATE, "题目在题单中重复", 409)
            seen.add(item.problem_id)

        see_all = await self._is_site_admin(user)
        found = {
            problem.id: problem
            for problem in await self.repo.list_accessible_problems(
                list(seen), viewer_id=user.id, see_all=see_all, set_id=problem_set.id,
                team_id=problem_set.team_id,
                org_id=problem_set.org_id,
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

    async def add_item(
        self, set_id: uuid.UUID, user: User, problem_id: uuid.UUID
    ) -> None:
        """增量编排：向题单末尾添加单题（题目须可加入；重复 409）。"""
        problem_set = await self.require_manage(user, set_id)
        if await self.repo.get_item(problem_set.id, problem_id) is not None:
            raise APIError(RESOURCE_DUPLICATE, "题目在题单中重复", 409)
        see_all = await self._is_site_admin(user)
        found = await self.repo.list_accessible_problems(
            [problem_id], viewer_id=user.id, see_all=see_all,
            team_id=problem_set.team_id, org_id=problem_set.org_id,
        )
        if not found:
            raise APIError(PARAM_FORMAT_INVALID, "题目未发布或不可见，不可加入题单", 400)
        max_order = await self.repo.get_max_sort_order(problem_set.id)
        await self.repo.create_item(
            ProblemSetItem(
                problem_set_id=problem_set.id,
                problem_id=problem_id,
                sort_order=(max_order + 1) if max_order is not None else 0,
                added_by=user.id,
            )
        )

    async def remove_item(
        self, set_id: uuid.UUID, user: User, problem_id: uuid.UUID
    ) -> None:
        """增量编排：从题单移除单题（题目不在题单 404）。"""
        problem_set = await self.require_manage(user, set_id)
        if await self.repo.get_item(problem_set.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该题单中", 404)
        await self.repo.delete_item(problem_set.id, problem_id)

    async def move_item(
        self, set_id: uuid.UUID, user: User, problem_id: uuid.UUID, position: int
    ) -> None:
        """增量编排：把单题移动到全局 0-based 位置并重排（越界按边界收敛）。"""
        problem_set = await self.require_manage(user, set_id)
        if await self.repo.get_item(problem_set.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该题单中", 404)
        ordered = await self.repo.list_item_problem_ids(problem_set.id)
        ordered.remove(problem_id)
        target = min(max(position, 0), len(ordered))
        ordered.insert(target, problem_id)
        await self.repo.set_item_orders(problem_set.id, ordered)

    async def arrange_page(
        self, set_id: uuid.UUID, user: User, body: ProblemSetItemsArrange
    ) -> None:
        """增量编排：按页整页批量提交（统一保存）。

        删除 / 本页重排 / 末尾追加在单事务内落库；候选校验与单条增量接口一致，
        只移动当前页内相对顺序，不触碰其他页题目。
        """
        problem_set = await self.require_manage(user, set_id)
        if body.appended_problem_ids:
            see_all = await self._is_site_admin(user)
            found = await self.repo.list_accessible_problems(
                list(body.appended_problem_ids),
                viewer_id=user.id,
                see_all=see_all,
                team_id=problem_set.team_id,
                org_id=problem_set.org_id,
            )
            if len(found) != len(body.appended_problem_ids):
                raise APIError(
                    PARAM_FORMAT_INVALID, "题目未发布或不可见，不可加入题单", 400
                )
        ordered = await self.repo.list_item_problem_ids(problem_set.id)
        await apply_page_arrange(
            self.repo,
            set_id=problem_set.id,
            ordered=ordered,
            body=body,
            added_by=user.id,
        )

    async def archive(self, set_id: uuid.UUID, user: User) -> ProblemSetSummary:
        """下线题单：status='archived'，退出题单中心；不做物理删除。"""
        problem_set = await self.require_manage(user, set_id)
        problem_set.status = ProblemSetStatus.ARCHIVED
        await self.db.flush()
        count = await self.repo.count_items([problem_set.id])
        return to_summary(problem_set, count.get(problem_set.id, 0))
    async def archive_by_org(self, org_id: uuid.UUID) -> None:
        """组织解散系统操作：该组织预设题单统一下线（无用户权限门）。"""
        await self.repo.archive_by_org(org_id)
