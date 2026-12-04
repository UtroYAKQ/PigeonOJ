"""请求内 Actor 装配：同一服务实例按用户缓存，避免重复查询全局/团队/组织角色。"""
from __future__ import annotations

import uuid

from app.access import Actor
from app.access.ports import GlobalRolePort, OrgRolePort, TeamRolePort


class ActorScope:
    """权限相关服务基类：子类在 __init__ 调用 `_init_actor_scope` 注入端口。"""

    _global_roles: GlobalRolePort
    _team_roles: TeamRolePort | None
    _org_roles: OrgRolePort | None
    _actor: Actor | None
    _actor_user_id: uuid.UUID | None

    def _init_actor_scope(
        self,
        *,
        global_roles: GlobalRolePort,
        team_roles: TeamRolePort | None = None,
        org_roles: OrgRolePort | None = None,
    ) -> None:
        self._global_roles = global_roles
        self._team_roles = team_roles
        self._org_roles = org_roles
        self._actor = None
        self._actor_user_id = None

    async def _actor_for(self, user: object | None) -> Actor:
        user_id = getattr(user, "id", None)
        if self._actor is None or self._actor_user_id != user_id:
            self._actor = await Actor.load(
                user,
                global_roles=self._global_roles,
                team_roles=self._team_roles,
                org_roles=self._org_roles,
            )
            self._actor_user_id = user_id
        return self._actor
    async def _is_site_admin(self, user: object | None) -> bool:
        """站点管理员门的唯一布尔入口；拒绝场景用 access.require_site_admin。"""
        return (await self._actor_for(user)).is_admin