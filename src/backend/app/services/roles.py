"""统一角色查询服务：团队 / 组织角色只从这里出，业务服务不再直连 RoleRepository。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import RoleCode, RoleLevel
from app.repositories.role import RoleRepository


def team_role_allows(codes: set[str], level: str) -> bool:
    """团队层级判定：creator ⊇ admin ⊇ member（团队域与端口共用的唯一口径）。"""
    if level == RoleLevel.CREATOR:
        return RoleCode.TEAM_CREATOR in codes
    if level == RoleLevel.ADMIN:
        return bool({RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN} & codes)
    return bool(
        {RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER} & codes
    )


class RoleService:
    """TeamRolePort / OrgRolePort 的公共实现（只读查询）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.roles = RoleRepository(db)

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

    async def org_ids_with_roles(
        self, user_id: uuid.UUID, codes: set[str]
    ) -> list[uuid.UUID]:
        return await self.roles.org_ids_with_roles(user_id, codes)