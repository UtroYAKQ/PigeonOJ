from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.access import require_org_role, require_site_admin
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT
from app.enums import OrgStatus
from app.models.org import Organization
from app.models.user import User
from app.repositories.org import OrgRepository
from app.repositories.problem import ProblemRepository
from app.repositories.role import RoleRepository
from app.repositories.team import TeamRepository
from app.repositories.user import UserRepository
from app.services.actor_scope import ActorScope
from app.services.ports import ProblemDetailPort
from app.services.problem_set.service import ProblemSetService
from app.services.roles import RoleService


class OrgBase(ActorScope):
    def __init__(
        self,
        db: AsyncSession,
        *,
        problems: ProblemDetailPort | None = None,
        problem_sets: ProblemSetService | None = None,
    ) -> None:
        self.db = db
        self.orgs = OrgRepository(db)
        self.roles = RoleRepository(db)
        self.role_service = RoleService(db)
        self.teams = TeamRepository(db)
        self.users = UserRepository(db)
        self.problem_repo = ProblemRepository(db)
        self._problems = problems
        self._problem_sets = problem_sets
        self._init_actor_scope(
            global_roles=self.role_service,
            org_roles=self.role_service,
        )

    def _require_problem_sets(self) -> ProblemSetService:
        if self._problem_sets is None:
            raise RuntimeError("OrgService 未装配 ProblemSetService（请经 deps Provider 构造）")
        return self._problem_sets

    def _require_problems(self) -> ProblemDetailPort:
        if self._problems is None:
            raise RuntimeError("OrgService 未装配 ProblemDetailPort（请经 deps Provider 构造）")
        return self._problems


    async def _org_or_404(self, org_id: uuid.UUID) -> Organization:
        org = await self.orgs.get_by_id(org_id)
        if org is None:
            raise APIError(RESOURCE_NOT_FOUND, "组织不存在", 404)
        return org

    async def require_site_admin(self, user: User) -> None:
        """断言站点管理员（创建 / 解散组织等全站级操作）。"""
        await require_site_admin(await self._actor_for(user))

    async def _active_org_or_error(self, org_id: uuid.UUID) -> Organization:
        org = await self._org_or_404(org_id)
        if org.status != OrgStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "组织已解散", 409)
        return org

    async def _require_org_roles(
        self, user: User, org_id: uuid.UUID, *, level: str = "admin"
    ) -> None:
        """校验组织角色：level='admin' 组织管理员；'member' 任意组织角色。

        站点 admin 视同拥有全部组织管理权（docs/contracts.md §5）。
        """
        await require_org_role(await self._actor_for(user), org_id, level=level)

    async def has_org_roles(
        self, user: User | None, org_id: uuid.UUID, *, level: str = "member"
    ) -> bool:
        """无异常版本的组织角色检查（其他模块判断组织题库可见性 / 管理权用）。"""
        return await (await self._actor_for(user)).has_org_roles(
            org_id, level=level
        )

    async def require_roles(
        self, user: User, org_id: uuid.UUID, *, level: str = "member"
    ) -> Organization:
        """路由层组织角色门：校验组织存在（404）+ active（解散 409）+ 角色（2003）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=level)
        return org