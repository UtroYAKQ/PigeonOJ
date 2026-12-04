"""团队域写操作：编辑与解散。"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.access import Actor
from app.core.exceptions import APIError, RESOURCE_STATE_CONFLICT
from app.enums import TeamStatus
from app.models.user import User
from app.schemas.team import TeamDetail, TeamUpdate


class TeamCrudCases:
    async def update(self, user: User, team_id: uuid.UUID, patch: TeamUpdate) -> TeamDetail:
        """编辑团队信息（team_creator / team_admin；缺省不动）。"""
        team = await self._active_team_or_error(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        if patch.name is not None:
            team.name = patch.name
        if patch.description is not None:
            team.description = patch.description
        if patch.avatar_url is not None:
            team.avatar_url = patch.avatar_url
        if patch.visibility is not None:
            team.visibility = patch.visibility
        await self.db.flush()
        return await self.get_detail(user, team.id)

    async def disband(self, user: User, team_id: uuid.UUID) -> None:
        """解散团队（软解散，创建者或站点 admin 兜底）：清理全部团队授权与成员状态（数据所有权节）。"""
        team = await self._team_or_404(team_id)
        if not (await Actor.load(user, global_roles=self.role_service)).is_admin:
            await self._require_team_roles(user, team.id, level="creator")
        if team.status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        team.status = TeamStatus.DISBANDED
        team.disbanded_at = datetime.now(timezone.utc)
        await self.roles.revoke_all_team_roles(team.id)
        await self.teams.exit_active_members([team.id], team.disbanded_at)