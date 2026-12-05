"""内容类资源策略：题解 / 评论 / 广场内容。

动作语义（docs/architecture.md §5.4）：
- MANAGE：仅作者本人（编辑内容，站点 admin 治理走独立端点）；
- MODERATE：作者本人或站点 admin（下架 / 治理）；
- VIEW：未公开内容仅作者与站点 admin 可读，拒绝按 404 处理，不泄漏存在性。
"""
from __future__ import annotations

from app.access.context import AccessRequest, Action, Actor
from app.access.decision import AccessDecision
from app.core.exceptions import AUTH_FORBIDDEN, RESOURCE_NOT_FOUND


class ContentPolicy:
    """作者 / 站点 admin 的内容权限基类；子类覆盖动作集与拒绝文案。"""

    actions: frozenset[Action] = frozenset(
        {Action.VIEW, Action.MANAGE, Action.MODERATE}
    )
    not_found_message = "内容不存在"
    manage_message = "无权限操作他人内容"

    def _is_owner(self, actor: Actor, resource: object) -> bool:
        user = actor.user
        if user is None:
            return False
        return getattr(resource, "user_id", None) == getattr(user, "id", None)

    async def authorize(self, request: AccessRequest) -> AccessDecision:
        actor = request.actor
        owner = self._is_owner(actor, request.resource)
        if request.action is Action.MANAGE:
            if owner:
                return AccessDecision()
            return AccessDecision.deny(AUTH_FORBIDDEN, self.manage_message, 403)
        if request.action is Action.VIEW:
            if owner or actor.is_admin:
                return AccessDecision()
            return AccessDecision.deny(
                RESOURCE_NOT_FOUND, self.not_found_message, 404
            )
        if request.action is Action.MODERATE:
            if owner or actor.is_admin:
                return AccessDecision()
            return AccessDecision.deny(AUTH_FORBIDDEN, self.manage_message, 403)
        return AccessDecision.deny(message="未定义的操作")


class SolutionPolicy(ContentPolicy):
    actions = frozenset({Action.VIEW, Action.MANAGE, Action.MODERATE})
    not_found_message = "题解不存在"
    manage_message = "无权限操作他人题解"


class CommentPolicy(ContentPolicy):
    actions = frozenset({Action.VIEW, Action.MODERATE})
    not_found_message = "评论不存在"
    manage_message = "无权限操作他人评论"


class PlazaPostPolicy(ContentPolicy):
    actions = frozenset({Action.VIEW, Action.MANAGE, Action.MODERATE})
    not_found_message = "广场内容不存在"
    manage_message = "无权限操作他人分享"