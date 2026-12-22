"""题单域基座：端口装配、可见性门、管理权与编排归属校验。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.access import (
    AccessRequest,
    Action,
    PolicySet,
    ProblemSetPolicy,
    require,
    require_site_admin,
)
from app.access.ports import OrgRolePort, TeamRolePort
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.models.problem_set import ProblemSet
from app.models.user import User
from app.repositories.problem import ProblemRepository
from app.repositories.problem_set import ProblemSetRepository
from app.services.actor_scope import ActorScope
from app.services.ports import (
    ProblemDetailPort,
    SubmissionCreatePort,
    SubmissionDispatchPort,
)
from app.services.roles import RoleService


class ProblemSetBase(ActorScope):
    def __init__(
        self,
        db: AsyncSession,
        *,
        problem_detail: ProblemDetailPort | None = None,
        team_roles: TeamRolePort | None = None,
        org_roles: OrgRolePort | None = None,
        submission_creator: SubmissionCreatePort | None = None,
        dispatcher: SubmissionDispatchPort | None = None,
    ) -> None:
        self.db = db
        self.role_service = RoleService(db)
        self.repo = ProblemSetRepository(db)
        self.problems = ProblemRepository(db)
        self._problem_detail = problem_detail
        self._team_roles = team_roles or RoleService(db)
        self._org_roles = org_roles or RoleService(db)
        self._policy = ProblemSetPolicy()
        self._access = PolicySet(self._policy)
        self._submission_creator = submission_creator
        self._dispatcher = dispatcher
        self._init_actor_scope(
            global_roles=self.role_service,
            team_roles=self._team_roles,
            org_roles=self._org_roles,
        )

    def _require_problem_detail(self) -> ProblemDetailPort:
        if self._problem_detail is None:
            raise RuntimeError("ProblemSetService 未装配 ProblemDetailPort（请经 deps Provider 构造）")
        return self._problem_detail

    def _require_submission_creator(self) -> SubmissionCreatePort:
        if self._submission_creator is None:
            raise RuntimeError("ProblemSetService 未装配 SubmissionCreatePort（请经 deps Provider 构造）")
        return self._submission_creator

    def _require_dispatcher(self) -> SubmissionDispatchPort:
        if self._dispatcher is None:
            raise RuntimeError("ProblemSetService 未装配 SubmissionDispatchPort（请经 deps Provider 构造）")
        return self._dispatcher


    async def _can_manage(self, user: User | None, problem_set: ProblemSet | None) -> bool:
        """单个题单的管理权限：委托 ProblemSetPolicy（admin / 团队管理 / 创建人）。"""
        return await self._policy.can_manage(
            await self._actor_for(user), problem_set
        )

    async def _get_visible(self, set_id: uuid.UUID, viewer: User | None) -> ProblemSet:
        """按可见性取题单：不存在 → 3001；私有 / 已下线对无权限者 → 2003。"""
        problem_set = await self.repo.get_by_id(set_id)
        if problem_set is None:
            raise APIError(RESOURCE_NOT_FOUND, "题单不存在", 404)
        if problem_set.org_id is not None or problem_set.team_id is not None:
            # 组织与团队题单仅在各自的上下文开放。
            raise APIError(RESOURCE_NOT_FOUND, "题单不存在", 404)
        await require(
            self._access,
            AccessRequest(
                actor=await self._actor_for(viewer),
                resource=problem_set,
                action=Action.VIEW,
            ),
        )
        return problem_set

    async def require_manage(self, user: User, set_id: uuid.UUID) -> ProblemSet:
        """取题单并断言管理权限（编辑 / 编排 / 下线共用）。"""
        problem_set = await self.repo.get_by_id(set_id)
        if problem_set is None:
            raise APIError(RESOURCE_NOT_FOUND, "题单不存在", 404)
        await require(
            self._access,
            AccessRequest(
                actor=await self._actor_for(user),
                resource=problem_set,
                action=Action.MANAGE,
            ),
        )
        return problem_set

    async def require_site_admin(self, user: User) -> None:
        """断言当前用户为题单管理角色（admin；管理后台列表入口用）。"""
        await require_site_admin(await self._actor_for(user))

    async def ensure_set_problem(
        self, set_id: uuid.UUID, problem_id: uuid.UUID, viewer: User | None
    ) -> ProblemSet:
        """题单上下文资源访问前置校验（docs/contracts.md §8.2）：

        题单必须可见（私有 / 已下线按可见性拦截），题目必须属于该题单（否则 3001）。
        """
        problem_set = await self._get_visible(set_id, viewer)
        if await self.repo.get_item(problem_set.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该题单中", 404)
        return problem_set