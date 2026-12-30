"""统一角色查询服务：团队 / 组织角色只从这里出，业务服务不再直连 RoleRepository。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession


from app.repositories.role import RoleRepository
from app.access import org_role_allows, team_role_allows


class RoleService:
    """GlobalRolePort / TeamRolePort / OrgRolePort 的公共实现（只读查询）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.roles = RoleRepository(db)

    async def global_role_codes(self, user_id: uuid.UUID) -> list[str]:
        return await self.roles.get_global_role_codes(user_id)

    async def team_role_codes(
        self, user_id: uuid.UUID, team_id: uuid.UUID
    ) -> list[str]:
        return await self.roles.get_team_role_codes(user_id, team_id)

    async def active_team_ids(self, user_id: uuid.UUID, team_ids: set[uuid.UUID]) -> set[uuid.UUID]:
        roles = await self.roles.get_team_roles_for_teams(user_id, list(team_ids))
        return {tid for tid, codes in roles.items() if team_role_allows(codes, "member")}

    async def managed_team_ids(self, user_id: uuid.UUID, team_ids: set[uuid.UUID]) -> set[uuid.UUID]:
        roles = await self.roles.get_team_roles_for_teams(user_id, list(team_ids))
        return {tid for tid, codes in roles.items() if team_role_allows(codes, "admin")}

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