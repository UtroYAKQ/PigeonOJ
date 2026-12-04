"""统一角色查询服务：团队 / 组织角色只从这里出，业务服务不再直连 RoleRepository。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AUTH_FORBIDDEN, APIError
from app.enums import RoleCode
from app.repositories.role import RoleRepository
from app.access import org_role_allows, team_role_allows

MANAGER_ROLE_CODES: set[str] = {RoleCode.ADMIN, RoleCode.TEAM_CREATOR}


class RoleService:
    """GlobalRolePort / TeamRolePort / OrgRolePort 的公共实现（只读查询 + 管理角色门）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.roles = RoleRepository(db)

    async def global_role_codes(self, user_id: uuid.UUID) -> list[str]:
        return await self.roles.get_global_role_codes(user_id)

    async def is_admin(self, user: object | None) -> bool:
        if user is None:
            return False
        return RoleCode.ADMIN in set(await self.global_role_codes(user.id))

    async def is_manager(self, user: object | None) -> bool:
        """题目管理角色：全局 admin / team_creator，或任意团队的 team_admin。"""
        if user is None:
            return False
        codes = set(await self.global_role_codes(user.id))
        if MANAGER_ROLE_CODES.intersection(codes):
            return True
        return bool(await self.roles.has_team_manager_role(user.id))

    async def require_manager(self, user: object | None) -> None:
        """要求题目管理角色，否则抛 2003。"""
        if not await self.is_manager(user):
            raise APIError(AUTH_FORBIDDEN, "无权限：需要管理角色", 403)

    async def team_role_codes(
        self, user_id: uuid.UUID, team_id: uuid.UUID
    ) -> list[str]:
        return await self.roles.get_team_role_codes(user_id, team_id)

    async def has_team_roles(
        self, user: object | None, team_id: uuid.UUID, *, level: str = "member"
    ) -> bool:
        """无异常版本的团队角色检查。"""
        if user is None:
            return False
        codes = set(await self.team_role_codes(user.id, team_id))
        return team_role_allows(codes, level)

    async def org_role_codes(
        self, user_id: uuid.UUID, org_id: uuid.UUID
    ) -> list[str]:
        return await self.roles.get_org_role_codes(user_id, org_id)

    async def has_org_roles(
        self, user: object | None, org_id: uuid.UUID, *, level: str = "member"
    ) -> bool:
        """无异常版本的组织角色检查。"""
        if user is None:
            return False
        codes = set(await self.org_role_codes(user.id, org_id))
        return org_role_allows(codes, level)

    async def org_ids_with_roles(
        self, user_id: uuid.UUID, codes: set[str]
    ) -> list[uuid.UUID]:
        return await self.roles.org_ids_with_roles(user_id, codes)