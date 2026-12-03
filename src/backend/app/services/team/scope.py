"""团队作用域用例基类：统一团队角色门与可选端口保护。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AUTH_FORBIDDEN, APIError
from app.enums import RoleLevel
from app.models.user import User
from app.services.access import Actor
from app.services.ports import TeamRolePort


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
        self._self_test = self_test
        self._dispatcher = dispatcher

    async def require_member(self, user: User, team_id: uuid.UUID) -> None:
        actor = await Actor.load(self.db, user, team_roles=self._team_roles)
        if not await actor.has_team_roles(team_id, level=RoleLevel.MEMBER):
            raise APIError(AUTH_FORBIDDEN, "非团队成员", 403)

    async def require_manager(self, user: User, team_id: uuid.UUID) -> None:
        actor = await Actor.load(self.db, user, team_roles=self._team_roles)
        if not await actor.has_team_roles(team_id, level=RoleLevel.ADMIN):
            raise APIError(AUTH_FORBIDDEN, "无权限管理该团队", 403)

    async def is_manager(self, user: User, team_id: uuid.UUID) -> bool:
        actor = await Actor.load(self.db, user, team_roles=self._team_roles)
        return await actor.has_team_roles(team_id, level=RoleLevel.ADMIN)

    def _require_self_test(self):
        if self._self_test is None:
            raise RuntimeError(f"{type(self).__name__} 未装配 SelfTestPort")
        return self._self_test

    def _require_dispatcher(self):
        if self._dispatcher is None:
            raise RuntimeError(f"{type(self).__name__} 未装配 SubmissionDispatcher")
        return self._dispatcher