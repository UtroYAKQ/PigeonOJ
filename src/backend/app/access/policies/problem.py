"""题目资源策略：只读 Actor 已解析的角色，判定题目自身可见性与管理权。"""
from __future__ import annotations

import uuid

from app.enums import ProblemStatus, ProblemVisibility, RoleCode, RoleLevel
from app.access.context import (
    GATE_ORG,
    GATE_VISIBILITY,
    AccessRequest,
    Action,
    Actor,
    Capability,
    Environment,
)
from app.access.decision import AccessDecision
from app.access.filters import ProblemVisibilityFilter


class ProblemPolicy:
    """题目资源策略；作用域门控由调用方经 `Environment.gates` 传入。"""

    actions = frozenset({Action.VIEW, Action.MANAGE, Action.REFERENCE})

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
        if actor.user is None and not actor.is_admin:
            return False
        return await actor.has_org_roles(org_id, level=RoleLevel.MEMBER)

    async def visibility_filter(
        self, actor: Actor, *, include_org: bool
    ) -> ProblemVisibilityFilter:
        """列表可见性规格：管理视图按组织聚合 + 本人创建；公开视图由仓储固定公开条件。"""
        viewer_id = getattr(actor.user, "id", None)
        if actor.is_admin:
            return ProblemVisibilityFilter(viewer_id=viewer_id, see_all=True)
        org_ids: frozenset[uuid.UUID] = frozenset()
        if include_org and viewer_id is not None:
            org_ids = await actor.org_ids_with_roles(
                {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER}
            )
        return ProblemVisibilityFilter(
            viewer_id=viewer_id, org_ids=org_ids
        )

    @staticmethod
    def distributed_gates(problem, *, full_access: bool = True) -> frozenset[str] | None:
        """题单、比赛或作业已确认容器权限与题目归属，组织题还须核实团队引用。"""
        if problem is None or problem.status != ProblemStatus.PUBLISHED:
            return None
        if problem.org_id is not None:
            if not full_access or not problem.referenced:
                return None
            return frozenset({GATE_VISIBILITY, GATE_ORG})
        if not full_access and problem.visibility != ProblemVisibility.PUBLIC:
            return None
        return frozenset({GATE_VISIBILITY})

    @staticmethod
    def practice_routes(
        visible: ProblemVisibilityFilter, problems, teams: dict[uuid.UUID, uuid.UUID]
    ) -> dict[uuid.UUID, uuid.UUID | None]:
        """个人练习优先使用独立权限，否则选择仍有授权的团队。缺失键表示锁定。"""
        routes = {}
        for problem in problems:
            if problem.status != ProblemStatus.PUBLISHED:
                continue
            if visible.see_all:
                routes[problem.id] = None
            elif problem.org_id is not None:
                if problem.org_id in visible.org_ids:
                    routes[problem.id] = None
                elif problem.id in teams:
                    routes[problem.id] = teams[problem.id]
            elif problem.visibility == ProblemVisibility.PUBLIC or problem.owner_id == visible.viewer_id:
                routes[problem.id] = None
        return routes

    async def authorize(self, request: AccessRequest) -> AccessDecision:
        actor = request.actor
        problem = request.resource
        manage = await self.can_manage(actor, problem)
        if request.action is Action.REFERENCE:
            # 团队题库引用来源池：全站公开题，或本组织组织题
            # （GATE_ORG 由调用方确认组织成员资格后置位）。
            if problem.org_id is not None:
                if GATE_ORG in request.environment.gates:
                    return AccessDecision()
            elif problem.visibility == ProblemVisibility.PUBLIC:
                return AccessDecision()
            return AccessDecision.deny(
                message="仅可引用本组织题库或全站公开题目"
            )
        if request.action is Action.MANAGE:
            if not manage:
                return AccessDecision.deny(message="无权限管理该题目")
            return AccessDecision(capabilities=frozenset({Capability.MANAGE}))
        if request.action is not Action.VIEW:
            return AccessDecision.deny(message="未定义的操作")
        if manage:
            return AccessDecision(capabilities=frozenset({Capability.MANAGE}))
        if problem.status != ProblemStatus.PUBLISHED:
            return AccessDecision.deny(message="无权限")
        environment: Environment = request.environment
        if problem.org_id is not None and GATE_ORG not in environment.gates:
            return AccessDecision.deny(message="无权限")
        if (
            GATE_VISIBILITY not in environment.gates
            and problem.visibility != ProblemVisibility.PUBLIC
        ):
            return AccessDecision.deny(message="无权限")
        return AccessDecision()