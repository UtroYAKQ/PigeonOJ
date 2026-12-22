"""比赛域报名。"""
from __future__ import annotations
import uuid

from app.access import Action
from app.core.exceptions import APIError, PARAM_FORMAT_INVALID, RESOURCE_DUPLICATE, RESOURCE_NOT_FOUND
from app.enums import RegistrationStatus
from app.models.contest import Contest, ContestRegistration
from app.models.user import User


class ContestRegistrationCases:
    async def _registration_context(
        self, user: User, contest_id: uuid.UUID, action: Action,
    ) -> tuple[Contest, ContestRegistration | None]:
        # Both workflows must use the same locked privacy/form settings; a shared
        # lock allows simultaneous registrations but not link rotation or form edits.
        await self._actor_for(user)
        contest = await self.repo.lock(contest_id, shared=True)
        if contest is None:
            raise APIError(RESOURCE_NOT_FOUND, "比赛不存在", 404)
        registration = await self.repo.get_registration(contest.id, user.id)
        registered = registration is not None and registration.status == RegistrationStatus.REGISTERED
        environment = await self._contest_environment(contest, user, registered=registered)
        await self._contest_decision(user, contest, action, environment=environment)
        return contest, registration

    async def register(self, user: User, contest_id: uuid.UUID, participant_identifier: str | None = None) -> None:
        contest, _ = await self._registration_context(user, contest_id, Action.REGISTER)
        if contest.identifier_prompt is not None and participant_identifier is None:
            raise APIError(PARAM_FORMAT_INVALID, "请按本场比赛要求填写参赛标识", 400)
        if contest.identifier_prompt is None and participant_identifier is not None:
            raise APIError(PARAM_FORMAT_INVALID, "本场比赛不收集参赛标识", 400)
        if not await self.repo.register(contest.id, user.id, participant_identifier):
            raise APIError(RESOURCE_DUPLICATE, "已报名该比赛", 409)

    async def update_participant_identifier(
        self, user: User, contest_id: uuid.UUID, participant_identifier: str,
    ) -> None:
        _, registration = await self._registration_context(user, contest_id, Action.EDIT_REGISTRATION)
        # EDIT_REGISTRATION requires an active registration owned by this user.
        assert registration is not None
        registration.participant_identifier = participant_identifier
        await self.db.flush()
