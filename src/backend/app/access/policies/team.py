"""团队资源策略：所有者级控制与加入申请可见性。

- CONTROL：团队创建者或站点 admin（解散团队、分配管理员等不可下放的控制）；
- APPLY：公开团队可直接申请，私有团队须凭邀请链接（链接校验属凭证，调用方负责）。
"""
from __future__ import annotations

from app.access.context import AccessRequest, Action, Actor
from app.access.decision import AccessDecision
from app.core.exceptions import AUTH_FORBIDDEN
from app.enums import TeamVisibility


class TeamPolicy:
    actions = frozenset({Action.CONTROL, Action.APPLY})

    def _is_creator(self, actor: Actor, team: object) -> bool:
        user = actor.user
        if user is None:
            return False
        return getattr(team, "creator_id", None) == getattr(user, "id", None)

    async def authorize(self, request: AccessRequest) -> AccessDecision:
        actor = request.actor
        team = request.resource
        if request.action is Action.CONTROL:
            if actor.is_admin or self._is_creator(actor, team):
                return AccessDecision()
            return AccessDecision.deny(
                AUTH_FORBIDDEN, "仅团队创建者可执行该操作", 403
            )
        if request.action is Action.APPLY:
            if TeamVisibility(team.visibility) == TeamVisibility.PUBLIC:
                return AccessDecision()
            return AccessDecision.deny(
                AUTH_FORBIDDEN, "私有团队仅可通过邀请链接申请加入", 403
            )
        return AccessDecision.deny(message="未定义的操作")