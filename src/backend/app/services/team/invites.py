from __future__ import annotations
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from app.core.exceptions import (
    APIError,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.core.redis import (
    TEAM_INVITE_KEY_PREFIX,
    get_redis,
    redis_get_model,
    redis_set_model,
)
from app.enums import (
    TeamStatus,
)
from app.models.user import User
from app.schemas.team import (
    TeamInviteCreated,
    TeamInviteResolved,
)
from pydantic import BaseModel


class TeamInvitePayload(BaseModel):
    """团队邀请链接 Redis 载荷（team:invite:<token>）。"""

    team_id: str


class TeamInviteCases:
    async def create_invite(self, user: User, team_id: uuid.UUID) -> TeamInviteCreated:
        """生成邀请链接令牌：写 Redis `team:invite:<token>`，TTL 取配置（默认 72h）。"""
        team = await self._active_team_or_error(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        token = secrets.token_hex(32)
        hours = int(await self.config.get_value("team", "invite.expire_hours", 72))
        expires_at = datetime.now(timezone.utc) + timedelta(hours=hours)
        await redis_set_model(
            f"{TEAM_INVITE_KEY_PREFIX}{token}",
            TeamInvitePayload(team_id=str(team.id)),
            max(hours * 3600, 1),
        )
        return TeamInviteCreated(token=token, expires_at=expires_at)

    async def resolve_invite(self, token: str) -> TeamInviteResolved:
        """解析邀请链接（public）：返回团队与有效期；无效 / 过期 3001，团队解散 3002。"""
        payload = await redis_get_model(f"{TEAM_INVITE_KEY_PREFIX}{token}", TeamInvitePayload)
        if payload is None:
            raise APIError(RESOURCE_NOT_FOUND, "邀请链接无效或已过期", 404)
        team = await self.teams.get_by_id(uuid.UUID(payload.team_id))
        if team is None or team.status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        ttl = int(await get_redis().ttl(f"{TEAM_INVITE_KEY_PREFIX}{token}"))
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(ttl, 1))
        return TeamInviteResolved(
            team_id=team.id, team_name=team.name, avatar_url=team.avatar_url, expires_at=expires_at
        )
