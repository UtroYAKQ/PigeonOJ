"""统一角色查询服务：团队 / 组织角色只从这里出，业务服务不再直连 RoleRepository。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.user import RoleRepository


class RoleService:
    """TeamRolePort / OrgRolePort 的公共实现（只读查询）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.roles = RoleRepository(db)

    async def team_role_codes(
        self, user_id: uuid.UUID, team_id: uuid.UUID
    ) -> list[str]:
        return await self.roles.get_team_role_codes(user_id, team_id)

    async def org_role_codes(
        self, user_id: uuid.UUID, org_id: uuid.UUID
    ) -> list[str]:
        return await self.roles.get_org_role_codes(user_id, org_id)

    async def org_ids_with_roles(
        self, user_id: uuid.UUID, codes: set[str]
    ) -> list[uuid.UUID]:
        return await self.roles.org_ids_with_roles(user_id, codes)