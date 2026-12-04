from __future__ import annotations
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    OrgStatus,
    RoleCode,
    RoleLevel,
)
from app.models.org import Organization
from app.models.user import User
from app.repositories.org import OrgRepository
from app.repositories.problem import ProblemRepository
from app.repositories.role import RoleRepository
from app.repositories.team import TeamRepository
from app.repositories.user import UserRepository
from app.access import Actor
from app.services.roles import RoleService
from app.services.ports import ProblemDetailPort


class OrgBase:
    def __init__(self, db: AsyncSession, *, problems: ProblemDetailPort | None = None) -> None:
        self.db = db
        self.orgs = OrgRepository(db)
        self.roles = RoleRepository(db)
        self.role_service = RoleService(db)
        self.teams = TeamRepository(db)
        self.users = UserRepository(db)
        self.problem_repo = ProblemRepository(db)
        self._problems = problems

    def _require_problems(self) -> ProblemDetailPort:
        if self._problems is None:
            raise RuntimeError("OrgService 未装配 ProblemDetailPort（请经 deps Provider 构造）")
        return self._problems

    async def _is_site_admin(self, user: User) -> bool:
        return (await Actor.load(user, global_roles=self.role_service)).is_admin

    async def _org_or_404(self, org_id: uuid.UUID) -> Organization:
        org = await self.orgs.get_by_id(org_id)
        if org is None:
            raise APIError(RESOURCE_NOT_FOUND, "组织不存在", 404)
        return org

    async def _active_org_or_error(self, org_id: uuid.UUID) -> Organization:
        org = await self._org_or_404(org_id)
        if org.status != OrgStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "组织已解散", 409)
        return org

    async def _require_org_roles(
        self, user: User, org_id: uuid.UUID, *, level: str = "admin"
    ) -> set[str]:
        """校验组织角色：level='admin' 组织管理员；'member' 任意组织角色。

        站点 admin 视同拥有全部组织管理权（docs/contracts.md §5）。
        """
        if await self._is_site_admin(user):
            return {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER}
        codes = set(await self.role_service.org_role_codes(user.id, org_id))
        if level == RoleLevel.ADMIN:
            if RoleCode.ORG_ADMIN not in codes:
                raise APIError(AUTH_FORBIDDEN, "仅组织管理员可执行该操作", 403)
        else:
            if not ({RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER} & codes):
                raise APIError(AUTH_FORBIDDEN, "非组织成员", 403)
        return codes

    async def has_org_roles(
        self, user: User | None, org_id: uuid.UUID, *, level: str = "member"
    ) -> bool:
        """无异常版本的组织角色检查（其他模块判断组织题库可见性 / 管理权用）。"""
        if user is None:
            return False
        return await self.role_service.has_org_roles(user, org_id, level=level)

    async def require_roles(
        self, user: User, org_id: uuid.UUID, *, level: str = "member"
    ) -> Organization:
        """路由层组织角色门：校验组织存在（404）+ active（解散 409）+ 角色（2003）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=level)
        return org




    
