"""比赛上下文策略：比赛状态与时间窗口只在这里判定，调用方拿结论。"""
from __future__ import annotations

from app.enums.contest import ContestStatus
from app.services.access.actions import Action
from app.services.access.decision import AccessDecision
from app.services.access.scope import Scope, ScopeKind


class ContestAccessPolicy:
    """比赛作用域下的资源可见性。

    比赛未结束时裁剪 tags（避免泄漏解法方向），并标记题解入口不可用；
    其他作用域（题库 / 团队 / 组织等）不应用比赛期限制。
    """

    async def authorize(
        self,
        actor: object | None,
        resource: object,
        scope: Scope,
        action: Action,
    ) -> AccessDecision:
        if scope.kind != ScopeKind.CONTEST:
            return AccessDecision()

        hidden_fields: set[str] = set()
        hidden_actions: set[Action] = set()
        if getattr(resource, "status", None) != ContestStatus.FINISHED:
            hidden_fields.add("tags")
            hidden_actions.add(Action.VIEW_EDITORIAL)

        return AccessDecision(
            hidden_fields=frozenset(hidden_fields),
            hidden_actions=frozenset(hidden_actions),
        )