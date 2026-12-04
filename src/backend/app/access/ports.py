"""授权内核端口：Subject 的角色查询由业务适配器注入实现。"""
from __future__ import annotations

import uuid
from typing import Protocol


class GlobalRolePort(Protocol):
    """全局角色查询端口（Actor 判定 admin 的唯一来源）。"""

    async def global_role_codes(self, user_id: uuid.UUID) -> list[str]: ...


class TeamRolePort(Protocol):
    """团队角色判定端口（其他上下文判断团队可见性 / 管理权）。"""

    async def has_team_roles(
        self, user: object | None, team_id: uuid.UUID, *, level: str = "member"
    ) -> bool: ...

    async def team_role_codes(
        self, user_id: uuid.UUID, team_id: uuid.UUID
    ) -> list[str]: ...


class OrgRolePort(Protocol):
    """组织角色判定端口（其他上下文判断组织题库可见性 / 管理权）。"""

    async def org_role_codes(
        self, user_id: uuid.UUID, org_id: uuid.UUID
    ) -> list[str]: ...

    async def org_ids_with_roles(
        self, user_id: uuid.UUID, codes: set[str]
    ) -> list[uuid.UUID]: ...