"""团队作用域用例基类：统一团队角色门与可选端口保护。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AUTH_FORBIDDEN, APIError
from app.enums import RoleLevel
from app.models.user import User
from app.access import Actor
from app.access.ports import TeamRolePort
from app.services.roles import RoleService


class TeamScopedCases:
    """团队空间用例的公共基类：角色门 + 可选端口保护。

    子类在 __init__ 中调用 super().__init__，只保留自身业务协作对象。
    """

    def __init__(
        self,
        db: AsyncSession,
        *,
        team_roles: TeamRolePort,
        self_test: object | None = None,
        dispatcher: object | None = None,
    ) -> None:
        self.db = db
        self._team_roles = team_roles
        self._global_roles = RoleService(db)
        self._self_test = self_test
        self._dispatcher = dispatcher
        self._actor: Actor | None = None
        self._actor_user_id: uuid.UUID | None = None

    async def _actor_for(self, user: User) -> Actor:
        """同一请求内复用 Actor（团队角色查询走 Actor 的按团队缓存）。"""
        user_id = getattr(user, "id", None)
        if self._actor is None or self._actor_user_id != user_id:
            self._actor = await Actor.load(
                user,
                global_roles=self._global_roles,
                team_roles=self._team_roles,
            )
            self._actor_user_id = user_id
        return self._actor

    async def require_member(self, user: User, team_id: uuid.UUID) -> None:
        actor = await self._actor_for(user)
        if not await actor.has_team_roles(team_id, level=RoleLevel.MEMBER):
            raise APIError(AUTH_FORBIDDEN, "非团队成员", 403)

    async def require_manager(self, user: User, team_id: uuid.UUID) -> None:
        actor = await self._actor_for(user)
        if not await actor.has_team_roles(team_id, level=RoleLevel.ADMIN):
            raise APIError(AUTH_FORBIDDEN, "无权限管理该团队", 403)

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