"""题目资源策略：只读 Actor 已解析的角色，判定题目自身可见性与管理权。"""
from __future__ import annotations

import uuid

from app.enums import ProblemStatus, ProblemVisibility, RoleLevel
from app.access.context import (
    GATE_ORG,
    GATE_VISIBILITY,
    Action,
    Actor,
    Capability,
    Environment,
)
from app.access.decision import AccessDecision


class ProblemPolicy:
    """题目资源策略；作用域门控由调用方经 `Environment.gates` 传入。"""

    async def can_manage(self, actor: Actor, problem: object | None) -> bool:
        if actor.is_admin:
            return True
        if actor.user is None or problem is None:
            return False
        if problem.org_id is not None:
            return await actor.has_org_roles(problem.org_id, level=RoleLevel.MEMBER)
        return problem.owner_id == actor.user.id

    async def can_manage_org(self, actor: Actor, org_id: uuid.UUID) -> bool:
        """组织题可见性门：站点 admin 或该组织成员（org_admin / org_member）。"""
        if actor.is_admin:
            return True
        if actor.user is None:
            return False
        return await actor.has_org_roles(org_id, level=RoleLevel.MEMBER)

    async def authorize(
        self,
        actor: Actor,
        resource: object,
        environment: Environment,
        action: Action,
    ) -> AccessDecision:
        problem = resource
        manage = await self.can_manage(actor, problem)
        if action is Action.MANAGE and not manage:
            return AccessDecision.deny(message="无权限管理该题目")
        if manage:
            return AccessDecision(capabilities=frozenset({Capability.MANAGE}))
        if problem.status != ProblemStatus.PUBLISHED:
            return AccessDecision.deny(message="无权限")
        if problem.org_id is not None and GATE_ORG not in environment.gates:
            return AccessDecision.deny(message="无权限")
        if (
            GATE_VISIBILITY not in environment.gates
            and problem.visibility != ProblemVisibility.PUBLIC
        ):
            return AccessDecision.deny(message="无权限")
        return AccessDecision()