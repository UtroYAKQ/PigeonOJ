"""比赛资源策略 + 作用域收紧策略。"""
from __future__ import annotations

from app.core.exceptions import (
    AUTH_NOT_LOGGED_IN, RESOURCE_DUPLICATE, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT,
)
from app.enums import ContestStatus, ContestType, ContestVisibility, RoleLevel
from app.access.context import (
    AccessField,
    AccessRequest,
    Action,
    Actor,
    Capability,
    ScopeKind,
)
from app.access.decision import AccessDecision
from app.utils.datetime import ensure_utc as _aware


def contest_phase(contest, now):
    """访问时刻的正式比赛阶段：赛中为半开区间 [start_time, end_time)。"""
    if now < _aware(contest.start_time):
        return ContestStatus.SCHEDULED
    return ContestStatus.FINISHED if now >= _aware(contest.end_time) else ContestStatus.RUNNING


class ContestPolicy:
    """比赛资源策略：管理权、团队封闭、看题/提交/提交记录时间窗口的唯一实现。"""

    actions = frozenset(
        {
            Action.MANAGE,
            Action.VIEW,
            Action.VIEW_PROBLEMS,
            Action.LIST,
            Action.VIEW_SUBMISSIONS,
            Action.REGISTER,
            Action.EDIT_REGISTRATION,
            Action.SUBMIT,
        }
    )

    async def can_manage(self, actor: Actor, contest: object | None) -> bool:
        if actor.is_admin:
            return True
        if actor.user is None or contest is None:
            return False
        if contest.contest_type == ContestType.TEAM and contest.team_id is not None:
            return await actor.has_team_roles(contest.team_id, level=RoleLevel.ADMIN)
        return contest.owner_id == actor.user.id

    async def _team_gate(
        self, actor: Actor, contest: object
    ) -> AccessDecision | None:
        """团队比赛封闭空间：管理者或任一团队成员可见，否则拒绝。"""
        if contest.contest_type != ContestType.TEAM or contest.team_id is None:
            return None
        if await self.can_manage(actor, contest):
            return None
        if await actor.has_team_roles(contest.team_id, level=RoleLevel.MEMBER):
            return None
        return AccessDecision.deny(message="非团队成员，无权查看该比赛")

    async def _unlisted_gate(self, actor: Actor, contest: object, environment) -> AccessDecision | None:
        # 链接不改团队范围，也不给参与者管理权限；旧的正式报名是独立资格。
        if await self.can_manage(actor, contest):
            return None
        attributes = environment.contest
        if (
            actor.user is not None
            and attributes is not None
            and (attributes.registered or attributes.invite_granted)
            and await self._team_gate(actor, contest) is None
        ):
            return None
        return AccessDecision.deny(RESOURCE_NOT_FOUND, "比赛不存在", 404)

    async def authorize(self, request: AccessRequest) -> AccessDecision:
        actor = request.actor
        contest = request.resource
        environment = request.environment
        action = request.action

        unlisted = getattr(contest, "visibility", ContestVisibility.LISTED) == ContestVisibility.UNLISTED
        registered = bool(environment.contest and environment.contest.registered)

        if action is Action.MANAGE:
            if await self.can_manage(actor, contest):
                return AccessDecision(capabilities=frozenset({Capability.MANAGE}))
            if unlisted and (denied := await self._unlisted_gate(actor, contest, environment)):
                return denied
            return AccessDecision.deny(message="无权限管理该比赛")

        if unlisted and (denied := await self._unlisted_gate(actor, contest, environment)):
            return denied

        if action in (Action.REGISTER, Action.EDIT_REGISTRATION):
            if actor.user is None:
                return AccessDecision.deny(AUTH_NOT_LOGGED_IN, "请登录后报名", 401)
            if contest.contest_type == ContestType.TEAM and (
                contest.team_id is None
                or not await actor.has_team_roles(contest.team_id, level=RoleLevel.MEMBER)
            ):
                return AccessDecision.deny(message="仅团队成员可报名团队比赛")
            now = environment.now
            if action is Action.EDIT_REGISTRATION:
                if not registered:
                    return AccessDecision.deny(RESOURCE_STATE_CONFLICT, "尚未报名本场比赛", 409)
                if contest.identifier_prompt is None or now is None or now >= _aware(contest.start_time):
                    return AccessDecision.deny(RESOURCE_STATE_CONFLICT, "未启用参赛标识或比赛已开始", 409)
                return AccessDecision()
            if now is None or now < _aware(contest.register_start_time):
                return AccessDecision.deny(RESOURCE_STATE_CONFLICT, "报名尚未开始", 409)
            if now > _aware(contest.register_end_time):
                return AccessDecision.deny(RESOURCE_STATE_CONFLICT, "报名已截止", 409)
            if registered:
                return AccessDecision.deny(RESOURCE_DUPLICATE, "已报名该比赛", 409)
            return AccessDecision()

        if action is Action.VIEW:
            denied = await self._team_gate(actor, contest)
            return denied or AccessDecision()

        now = environment.now
        start = _aware(contest.start_time)
        end = _aware(contest.end_time)

        if action is Action.VIEW_PROBLEMS:
            denied = await self._team_gate(actor, contest)
            if denied is not None:
                return denied
            if await self.can_manage(actor, contest):
                return AccessDecision(
                    capabilities=frozenset({Capability.VIEW_ALL_PROBLEMS})
                )
            if now is not None and now < start:
                return AccessDecision.deny(message="比赛尚未开始，题目不可见")
            if now is not None and now < end and not registered:
                return AccessDecision.deny(
                    message="未报名该比赛，比赛结束后可查看题目并补题"
                )
            if (
                now is None
                and not registered
                and (
                    environment.contest is None
                    or environment.contest.state != ContestStatus.FINISHED
                )
            ):
                return AccessDecision.deny(
                    message="未报名该比赛，比赛结束后可查看题目并补题"
                )
            if registered:
                return AccessDecision(
                    capabilities=frozenset({Capability.VIEW_ALL_PROBLEMS})
                )
            return AccessDecision()

        if action is Action.VIEW_SUBMISSIONS:
            if await self.can_manage(actor, contest):
                return AccessDecision(
                    capabilities=frozenset({Capability.MANAGE, Capability.VIEW_ALL_SUBMISSIONS})
                )
            denied = await self._team_gate(actor, contest)
            if denied is not None:
                return denied
            if actor.user is None:
                return AccessDecision.deny(message="请登录后查看提交记录")
            state = environment.contest.state if environment.contest else None
            if (now is not None and now >= end) or (now is None and state == ContestStatus.FINISHED):
                return AccessDecision(capabilities=frozenset({Capability.VIEW_ALL_SUBMISSIONS}))
            if registered and (
                (now is not None and start <= now < end)
                or (now is None and state == ContestStatus.RUNNING)
            ):
                # 默认只看自己的提交；查询层仅凭明确资格才解除用户筛选。
                return AccessDecision()
            return AccessDecision.deny(message="赛前不可查看提交记录，赛中仅报名者可查看自己的提交")

        if action is Action.LIST:
            if await self.can_manage(actor, contest):
                return AccessDecision()
            denied = await self._team_gate(actor, contest)
            if denied is not None:
                return denied
            if now is not None and now < end:
                return AccessDecision.deny(
                    message="比赛期间提交记录不可见，结束后开放查看"
                )
            if (
                now is None
                and environment.contest is not None
                and environment.contest.state != ContestStatus.FINISHED
            ):
                return AccessDecision.deny(
                    message="比赛期间提交记录不可见，结束后开放查看"
                )
            return AccessDecision()

        if action is Action.SUBMIT:
            # 团队比赛封闭空间：交题也必须是团队成员（退队/被踢后报名记录残留不再可交）
            denied = await self._team_gate(actor, contest)
            if denied is not None:
                return denied
            if now is not None and now < start:
                if await self.can_manage(actor, contest):
                    return AccessDecision(capabilities=frozenset({Capability.SUBMIT, Capability.PRE_TEST}))
                return AccessDecision.deny(message="比赛尚未开始，不可提交")
            if now is not None and now < end and not registered:
                return AccessDecision.deny(
                    message="未报名该比赛，比赛结束后开放补题"
                )
            if (
                now is None
                and environment.contest is not None
                and environment.contest.state != ContestStatus.FINISHED
                and not registered
            ):
                return AccessDecision.deny(
                    message="未报名该比赛，比赛结束后开放补题"
                )
            if now is not None and now >= end:
                return AccessDecision(capabilities=frozenset({Capability.SUBMIT, Capability.UPSOLVE}))
            return AccessDecision(capabilities=frozenset({Capability.SUBMIT}))

        return AccessDecision.deny(message="未定义的操作")


class ContestScopePolicy:
    """比赛未结束时收紧题目标签与题解入口；其他作用域不施加比赛期限制。"""

    scope_kinds = frozenset({ScopeKind.CONTEST})

    async def apply(
        self, decision: AccessDecision, request: AccessRequest
    ) -> AccessDecision:
        if request.scope.kind != ScopeKind.CONTEST:
            return decision
        contest = request.environment.contest
        if contest is not None and contest.state == ContestStatus.FINISHED:
            return decision
        return decision.tighten(
            hidden_fields=frozenset({AccessField.TAGS}),
            hidden_actions=frozenset({Action.VIEW_EDITORIAL}),
        )