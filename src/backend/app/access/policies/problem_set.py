"""题单资源策略：只读 Actor 已解析的角色，判定题单可见性与管理权。"""
from __future__ import annotations

from app.enums import ProblemSetStatus, ProblemSetVisibility, RoleLevel
from app.access.context import AccessRequest, Action, Actor, Capability
from app.access.decision import AccessDecision


class ProblemSetPolicy:
    actions = frozenset({Action.VIEW, Action.MANAGE})

    async def can_manage(self, actor: Actor, problem_set: object | None) -> bool:
        if actor.is_admin:
            return True
        if actor.user is None or problem_set is None:
            return False
        if problem_set.team_id is not None:
            return await actor.has_team_roles(
                problem_set.team_id, level=RoleLevel.ADMIN
            )
        org_id = getattr(problem_set, "org_id", None)
        if org_id is not None:
            return await actor.has_org_roles(org_id, level=RoleLevel.ADMIN)
        return actor.user.id == problem_set.owner_id

    async def _is_team_member(self, actor: Actor, problem_set: object) -> bool:
        if actor.user is None or getattr(problem_set, "team_id", None) is None:
            return False
        return await actor.has_team_roles(
            problem_set.team_id, level=RoleLevel.MEMBER
        )

    async def _is_org_member(self, actor: Actor, problem_set: object) -> bool:
        org_id = getattr(problem_set, "org_id", None)
        if actor.user is None or org_id is None:
            return False
        return await actor.has_org_roles(org_id, level=RoleLevel.MEMBER)

    async def authorize(self, request: AccessRequest) -> AccessDecision:
        actor = request.actor
        problem_set = request.resource
        manage = await self.can_manage(actor, problem_set)
        if request.action is Action.MANAGE:
            if not manage:
                return AccessDecision.deny(message="无权限管理该题单")
            return AccessDecision(capabilities=frozenset({Capability.MANAGE}))
        if request.action is not Action.VIEW:
            return AccessDecision.deny(message="未定义的操作")
        # 团队上下文归档题单仅保留当前团队管理者的访问资格；站点管理权
        # 不替代团队管理角色（后台独立管理路径仍可使用 MANAGE）。
        if problem_set.status == ProblemSetStatus.ARCHIVED and problem_set.team_id is not None:
            if await actor.has_team_roles(problem_set.team_id, level=RoleLevel.ADMIN):
                return AccessDecision(capabilities=frozenset({Capability.MANAGE}))
            return AccessDecision.deny(message="无权限：题单不可见")
        if manage:
            return AccessDecision(capabilities=frozenset({Capability.MANAGE}))

        if problem_set.status == ProblemSetStatus.ARCHIVED:
            return AccessDecision.deny(message="无权限：题单不可见")

        is_owner = actor.user is not None and actor.user.id == problem_set.owner_id
        if problem_set.team_id is not None:
            # 团队题单是封闭空间：owner 身份不能绕开团队成员门（退队后即失去访问权）
            if await self._is_team_member(actor, problem_set):
                return AccessDecision()
            return AccessDecision.deny(message="无权限：题单不可见")

        if getattr(problem_set, "org_id", None) is not None:
            # 组织题单是组织封闭空间：owner 身份不能绕开组织成员门
            if await self._is_org_member(actor, problem_set):
                return AccessDecision()
            return AccessDecision.deny(message="无权限：题单不可见")

        active = problem_set.status == ProblemSetStatus.ACTIVE
        if active and (
            problem_set.visibility == ProblemSetVisibility.PUBLIC or is_owner
        ):
            return AccessDecision()
        if is_owner:
            return AccessDecision()
        return AccessDecision.deny(message="无权限：题单不可见")
