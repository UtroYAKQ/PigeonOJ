"""比赛域报名。"""
from __future__ import annotations
import logging
import uuid
from app.core.exceptions import APIError, AUTH_FORBIDDEN, PARAM_FORMAT_INVALID, RESOURCE_DUPLICATE, RESOURCE_STATE_CONFLICT
from app.access import require_team_role
from app.enums import (
    ContestType,
    RegistrationStatus,
)
from app.models.contest import Contest, ContestRegistration
from app.models.user import User
from app.utils.datetime import ensure_utc as _aware, utcnow as _now

logger = logging.getLogger(__name__)

class ContestRegistrationCases:
    async def _registration_contest(self, user: User, contest_id: uuid.UUID) -> Contest:
        contest = await self._get_contest(contest_id)
        if contest.contest_type == ContestType.TEAM:
            # 团队比赛：仅团队成员可报名（docs/contracts.md §3.1）
            if contest.team_id is None:
                raise APIError(AUTH_FORBIDDEN, "仅团队成员可报名团队比赛", 403)
            await require_team_role(await self._actor_for(user), contest.team_id)
        await self.repo.lock_identifier_config(contest, shared=True)
        return contest

    async def register(self, user: User, contest_id: uuid.UUID, participant_identifier: str | None = None) -> None:
        contest = await self._registration_contest(user, contest_id)
        now = _now()
        if now < _aware(contest.register_start_time):
            raise APIError(RESOURCE_STATE_CONFLICT, "报名尚未开始", 409)
        if now > _aware(contest.register_end_time):
            raise APIError(RESOURCE_STATE_CONFLICT, "报名已截止", 409)
        if contest.identifier_prompt is not None and participant_identifier is None:
            raise APIError(PARAM_FORMAT_INVALID, "请按本场比赛要求填写参赛标识", 400)
        if contest.identifier_prompt is None and participant_identifier is not None:
            raise APIError(PARAM_FORMAT_INVALID, "本场比赛不收集参赛标识", 400)
        existing = await self.repo.get_registration(contest.id, user.id)
        if existing is not None:
            if existing.status == RegistrationStatus.REGISTERED:
                raise APIError(RESOURCE_DUPLICATE, "已报名该比赛", 409)
            existing.participant_identifier = participant_identifier
            existing.status = RegistrationStatus.REGISTERED  # 取消后重新报名（复用唯一行）
            await self.db.flush()
            return
        await self.repo.register(
            ContestRegistration(contest_id=contest.id, user_id=user.id,
                                participant_identifier=participant_identifier)
        )

    async def update_participant_identifier(
        self, user: User, contest_id: uuid.UUID, participant_identifier: str,
    ) -> None:
        contest = await self._registration_contest(user, contest_id)
        if contest.identifier_prompt is None or _now() >= _aware(contest.start_time):
            raise APIError(RESOURCE_STATE_CONFLICT, "未启用参赛标识或比赛已开始", 409)
        registration = await self.repo.get_registration(contest.id, user.id)
        if registration is None or registration.status != RegistrationStatus.REGISTERED:
            raise APIError(RESOURCE_STATE_CONFLICT, "尚未报名本场比赛", 409)
        registration.participant_identifier = participant_identifier
        await self.db.flush()
