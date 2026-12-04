"""比赛域报名。"""
from __future__ import annotations
import logging
import uuid
from app.core.exceptions import APIError, AUTH_FORBIDDEN, RESOURCE_DUPLICATE, RESOURCE_STATE_CONFLICT
from app.access import require_team_role
from app.enums import (
    ContestType,
    RegistrationStatus,
)
from app.models.contest import ContestRegistration
from app.models.user import User
from app.utils.datetime import ensure_utc as _aware, utcnow as _now

logger = logging.getLogger(__name__)

class ContestRegistrationCases:
    async def register(self, user: User, contest_id: uuid.UUID) -> None:
        contest = await self._get_contest(contest_id)
        if contest.contest_type == ContestType.TEAM:
            # 团队比赛：仅团队成员可报名（docs/contracts.md §3.1）
            if contest.team_id is None:
                raise APIError(AUTH_FORBIDDEN, "仅团队成员可报名团队比赛", 403)
            await require_team_role(await self._actor_for(user), contest.team_id)
        now = _now()
        if now < _aware(contest.register_start_time):
            raise APIError(RESOURCE_STATE_CONFLICT, "报名尚未开始", 409)
        if now > _aware(contest.register_end_time):
            raise APIError(RESOURCE_STATE_CONFLICT, "报名已截止", 409)
        existing = await self.repo.get_registration(contest.id, user.id)
        if existing is not None:
            if existing.status == RegistrationStatus.REGISTERED:
                raise APIError(RESOURCE_DUPLICATE, "已报名该比赛", 409)
            existing.status = RegistrationStatus.REGISTERED  # 取消后重新报名（复用唯一行）
            await self.db.flush()
            return
        await self.repo.register(
            ContestRegistration(contest_id=contest.id, user_id=user.id)
        )
