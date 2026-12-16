from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.access import (
    AccessRequest,
    Action,
    PolicySet,
    TeamPolicy,
    require,
    require_team_role,
)
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT
from app.enums import TeamStatus
from app.models.team import Team
from app.models.user import User
from app.repositories.inbox import InboxRepository
from app.repositories.role import RoleRepository
from app.repositories.team import TeamRepository
from app.services.actor_scope import ActorScope
from app.services.roles import RoleService
from app.services.system_config import ConfigService


class TeamBase(ActorScope):
    def __init__(self, db: AsyncSession, *, config: ConfigService | None = None) -> None:
        self.db = db
        self.teams = TeamRepository(db)
        self.inbox = InboxRepository(db)
        self.roles = RoleRepository(db)
        self.role_service = RoleService(db)
        self.config = config or ConfigService(db)
        self._policy = TeamPolicy()
        self._init_actor_scope(
            global_roles=self.role_service,
            team_roles=self.role_service,
        )

    async def _team_or_404(self, team_id: uuid.UUID) -> Team:
        team = await self.teams.get_by_id(team_id)
        if team is None:
            raise APIError(RESOURCE_NOT_FOUND, "团队不存在", 404)
        return team

    async def get_team_or_404(self, team_id: uuid.UUID) -> Team:
        """跨上下文只读入口：按 id 取团队，不存在 404。"""
        return await self._team_or_404(team_id)

    async def _active_team_or_error(self, team_id: uuid.UUID) -> Team:
        team = await self._team_or_404(team_id)
        if team.status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        return team

    async def _require_team_roles(
        self, user: User, team_id: uuid.UUID, *, level: str = "admin"
    ) -> None:
        """校验团队角色：level='creator' 仅创建者；'admin' 创建者 / 管理员；
        'member' 任意团队角色（creator ⊇ admin ⊇ member）。"""
        await require_team_role(await self._actor_for(user), team_id, level=level)
    async def _require_team_control(self, user: User, team: Team) -> None:
        """团队所有者级控制门（创建者或站点 admin）：解散团队、分配管理员。"""
        await require(
            PolicySet(self._policy),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=team,
                action=Action.CONTROL,
            ),
        )

    async def _require_team_apply(self, user: User, team: Team) -> None:
        """加入申请可见性门：公开团队放行，私有团队要求邀请链接。"""
        await require(
            PolicySet(self._policy),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=team,
                action=Action.APPLY,
            ),
        )
