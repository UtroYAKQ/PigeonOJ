"""题目资源策略：只读 Actor 已解析的角色，判定题目自身可见性与管理权。"""
from __future__ import annotations

from app.enums import ProblemStatus, ProblemVisibility, RoleCode
from app.services.access.context import (
    GATE_ORG,
    GATE_VISIBILITY,
    Action,
    Actor,
    Capability,
    Environment,
)
from app.services.access.decision import AccessDecision


class ProblemPolicy:
    """题目资源策略；作用域门控由调用方经 `Environment.gates` 传入。"""

    async def can_manage(self, actor: Actor, problem: object) -> bool:
        if actor.is_admin:
            return True
        if problem.org_id is not None:
            if actor.user is None:
                return False
            org_ids = await actor.org_ids_with_roles(
                {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER}
            )
            return problem.org_id in org_ids
        return actor.user is not None and problem.owner_id == actor.user.id

    async def authorize(
        self,
        actor: Actor,
        resource: object,
        scope: object,
        environment: Environment,
        action: Action,
    ) -> AccessDecision:
        problem = resource
        manage = await self.can_manage(actor, problem)
        if action is Action.MANAGE and not manage:
            return AccessDecision.deny()
        if manage:
            return AccessDecision(capabilities=frozenset({Capability.MANAGE}))
        if problem.status != ProblemStatus.PUBLISHED:
            return AccessDecision.deny()
        if problem.org_id is not None and GATE_ORG not in environment.gates:
            return AccessDecision.deny()
        if (
            GATE_VISIBILITY not in environment.gates
            and problem.visibility != ProblemVisibility.PUBLIC
        ):
            return AccessDecision.deny()
        return AccessDecision()