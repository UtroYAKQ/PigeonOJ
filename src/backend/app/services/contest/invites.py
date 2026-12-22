"""正式赛邀请链接：访问资格与正式报名分别管理。"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid

from app.access import require_team_role
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT
from app.enums import ContestType, ContestVisibility
from app.models.user import User
from app.schemas.contest import ContestInviteDestination, ContestInviteLink


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class ContestInviteCases:
    async def renew_invite_link(self, contest_id: uuid.UUID, user: User) -> ContestInviteLink:
        contest = await self.require_manage(user, contest_id, for_update=True)
        if contest.visibility != ContestVisibility.UNLISTED:
            raise APIError(RESOURCE_STATE_CONFLICT, "仅链接可见的比赛才能生成邀请", 409)
        token = secrets.token_urlsafe(32)
        contest.invite_token_hash = _digest(token)
        await self.db.flush()
        return ContestInviteLink(token=token)

    async def revoke_invite_link(self, contest_id: uuid.UUID, user: User) -> None:
        contest = await self.require_manage(user, contest_id, for_update=True)
        contest.invite_token_hash = None
        await self.db.flush()

    async def redeem_invite_link(
        self, contest_id: uuid.UUID, user: User, token: str,
    ) -> ContestInviteDestination:
        token_hash = _digest(token)
        # 赛行锁将兑换与重签、撤销串行；兑换行另外绑定代次，保证旧授权不能复活。
        contest = await self.repo.lock(contest_id)
        if (
            contest is None
            or contest.visibility != ContestVisibility.UNLISTED
            or not contest.invite_token_hash
            or not hmac.compare_digest(token_hash, contest.invite_token_hash)
        ):
            raise APIError(RESOURCE_NOT_FOUND, "比赛邀请无效或已撤销", 404)
        if contest.contest_type == ContestType.TEAM:
            if contest.team_id is None:
                raise APIError(RESOURCE_NOT_FOUND, "比赛邀请无效或已撤销", 404)
            await require_team_role(await self._actor_for(user), contest.team_id)
        await self.repo.grant_invite(contest.id, user.id, token_hash)
        return ContestInviteDestination(contest_type=contest.contest_type, team_id=contest.team_id)
