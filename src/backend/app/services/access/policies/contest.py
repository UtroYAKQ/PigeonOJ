"""比赛作用域策略：只在比赛作用域上收紧，不负责资源自身可见性。"""
from __future__ import annotations

from app.enums.contest import ContestStatus
from app.services.access.context import Action, Environment, Scope, ScopeKind
from app.services.access.decision import AccessDecision


class ContestScopePolicy:
    """比赛未结束时收紧题目标签与题解入口；其他作用域不施加比赛期限制。"""

    async def apply(
        self,
        decision: AccessDecision,
        actor: object | None,
        resource: object,
        scope: object,
        environment: Environment,
        action: Action,
    ) -> AccessDecision:
        if not isinstance(scope, Scope) or scope.kind != ScopeKind.CONTEST:
            return decision
        contest = environment.contest
        if contest is not None and contest.state == ContestStatus.FINISHED:
            return decision
        return decision.tighten(
            hidden_fields=frozenset({"tags"}),
            hidden_actions=frozenset({Action.VIEW_EDITORIAL}),
        )