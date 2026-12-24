"""团队作用域用例基类：统一团队角色门与可选端口保护。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.access import Action, ProblemGrant, ProblemPolicy, require_team_role
from app.access.ports import OrgRolePort, TeamRolePort
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import RoleLevel
from app.models.user import User
from app.repositories.problem import ProblemRepository
from app.services.actor_scope import ActorScope
from app.services.roles import RoleService


class TeamScopedCases(ActorScope):
    """团队空间用例的公共基类：角色门 + 可选端口保护。

    子类在 __init__ 中调用 super().__init__，只保留自身业务协作对象。
    """

    def __init__(
        self,
        db: AsyncSession,
        *,
        team_roles: TeamRolePort,
        org_roles: OrgRolePort | None = None,
        self_test: object | None = None,
        dispatcher: object | None = None,
    ) -> None:
        self.db = db
        self._team_problems = ProblemRepository(db)
        self._team_roles = team_roles
        self._global_roles = RoleService(db)
        self._self_test = self_test
        self._dispatcher = dispatcher
        self._init_actor_scope(
            global_roles=self._global_roles,
            team_roles=team_roles,
            org_roles=org_roles or RoleService(db),
        )

    async def distributed_problem_grant(
        self, user: User, team_id: uuid.UUID, problem_id: uuid.UUID, action: Action,
        *, homework_id: uuid.UUID | None = None,
    ) -> ProblemGrant:
        problem = await self._team_problems.team_problem_access(team_id, problem_id)
        gates = ProblemPolicy.distributed_gates(problem)
        if gates is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        return ProblemGrant(user.id, problem_id, action, gates, team_id, homework_id)

    async def require_member(self, user: User, team_id: uuid.UUID) -> None:
        await require_team_role(
            await self._actor_for(user), team_id, level=RoleLevel.MEMBER
        )

    async def require_manager(self, user: User, team_id: uuid.UUID) -> None:
        await require_team_role(
            await self._actor_for(user), team_id, level=RoleLevel.ADMIN
        )

    async def is_manager(self, user: User, team_id: uuid.UUID) -> bool:
        actor = await self._actor_for(user)
        return await actor.has_team_roles(team_id, level=RoleLevel.ADMIN)

    def _require_self_test(self):
        if self._self_test is None:
            raise RuntimeError(f"{type(self).__name__} 未装配 SelfTestPort")
        return self._self_test

    def _require_dispatcher(self):
        if self._dispatcher is None:
            raise RuntimeError(f"{type(self).__name__} 未装配 SubmissionDispatchPort")
        return self._dispatcher