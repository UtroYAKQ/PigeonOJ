"""比赛域报名。"""
from __future__ import annotations
import uuid
from app.access import Action
from app.core.exceptions import APIError, RESOURCE_DUPLICATE, RESOURCE_NOT_FOUND
from app.enums import RegistrationStatus
from app.models.user import User

class ContestRegistrationCases:
    async def register(self, user: User, contest_id: uuid.UUID) -> None:
        # 共享场次锁允许不同用户同时报名，但会与可见性切换、撤销和重签互斥。
        await self._actor_for(user)
        contest = await self.repo.lock(contest_id, shared=True)
        if contest is None:
            raise APIError(RESOURCE_NOT_FOUND, "比赛不存在", 404)
        existing = await self.repo.get_registration(contest.id, user.id)
        registered = existing is not None and existing.status == RegistrationStatus.REGISTERED
        environment = await self._contest_environment(contest, user, registered=registered)
        await self._contest_decision(user, contest, Action.REGISTER, environment=environment)
        if not await self.repo.register(contest.id, user.id):
            # 并发报名的请求可能同时经过策略，最终仍由唯一键保证同一用户只成功一次。
            raise APIError(RESOURCE_DUPLICATE, "已报名该比赛", 409)
