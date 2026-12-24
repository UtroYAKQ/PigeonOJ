"""比赛域基座：端口装配、权限门控、可见性窗口与通用装配 helper。"""
from __future__ import annotations

import logging
from datetime import datetime
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.access import (
    AccessDecision,
    AccessRequest,
    Action,
    Capability,
    ContestPolicy,
    ProblemGrant,
    ProblemPolicy,
    ContestScopePolicy,
    Environment,
    PolicySet,
    Scope,
    require,
    require_site_admin,
)
from app.access.ports import TeamRolePort
from app.access import contest_phase
from app.core.exceptions import (
    APIError,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import ContestVisibility, RegistrationStatus
from app.models.contest import Contest
from app.models.user import User
from app.repositories.virtual import VirtualRepository
from app.repositories.contest import ContestRepository
from app.repositories.contest_lifecycle import ContestLifecycleRepository
from app.repositories.contest_ranking import ContestRankingRepository
from app.repositories.contest_submission import ContestSubmissionQueryRepository
from app.services.actor_scope import ActorScope
from app.services.ports import (
    ContestSubmissionPort,
    ProblemDetailPort,
    SelfTestPort,
    SubmissionDetailPort,
    SubmissionDispatchPort,
)
from app.services.roles import RoleService
from app.services.system_config import ConfigService
from app.utils.datetime import utcnow as _now

logger = logging.getLogger(__name__)


class ContestBase(ActorScope):
    def __init__(
        self,
        db: AsyncSession,
        *,
        submitter: ContestSubmissionPort | None = None,
        dispatcher: SubmissionDispatchPort | None = None,
        problem_detail: ProblemDetailPort | None = None,
        submission_detail: SubmissionDetailPort | None = None,
        team_roles: TeamRolePort | None = None,
        config: ConfigService | None = None,
        contest_scope: ContestScopePolicy | None = None,
        self_test: SelfTestPort | None = None,
    ) -> None:
        self.db = db
        self.role_service = RoleService(db)
        self.repo = ContestRepository(db)
        self.virtual = VirtualRepository(db)
        self.lifecycle = ContestLifecycleRepository(db)
        self._contest_policy = ContestPolicy()
        self._contest_scope = contest_scope or ContestScopePolicy()
        self._contest_access = PolicySet(self._contest_policy, self._contest_scope)
        self.rankings = ContestRankingRepository(db)
        self.submissions = ContestSubmissionQueryRepository(db)
        self.config = config or ConfigService(db)
        self._self_test = self_test
        self._submitter = submitter
        self._dispatcher = dispatcher
        self._problem_detail = problem_detail
        self._submission_detail = submission_detail
        self._team_roles = team_roles or RoleService(db)
        self._init_actor_scope(
            global_roles=self.role_service,
            team_roles=self._team_roles,
        )

    def _require_submitter(self) -> ContestSubmissionPort:
        if self._submitter is None:
            raise RuntimeError("ContestService 未装配 ContestSubmissionPort（请经 deps Provider 构造）")
        return self._submitter

    def _require_dispatcher(self) -> SubmissionDispatchPort:
        if self._dispatcher is None:
            raise RuntimeError("ContestService 未装配 SubmissionDispatchPort（请经 deps Provider 构造）")
        return self._dispatcher

    def _require_problem_detail(self) -> ProblemDetailPort:
        if self._problem_detail is None:
            raise RuntimeError("ContestService 未装配 ProblemDetailPort（请经 deps Provider 构造）")
        return self._problem_detail

    def _require_submission_detail(self) -> SubmissionDetailPort:
        if self._submission_detail is None:
            raise RuntimeError("ContestService 未装配 SubmissionDetailPort（请经 deps Provider 构造）")
        return self._submission_detail


    async def _contest_environment(
        self, contest: Contest, user: User | None, *, now: datetime | None = None,
        registered: bool | None = None,
    ) -> Environment:
        now = now if now is not None else _now()
        if registered is None:
            registered = await self._is_registered(contest, user) if user is not None else False
        invite_granted = (
            user is not None
            and not registered
            and contest.visibility == ContestVisibility.UNLISTED
            and await self.repo.has_invite_grant(contest.id, user.id)
        )
        return Environment.for_contest(
            contest_phase(contest, now),
            now=now,
            registered=registered,
            frozen=bool(contest.board_frozen),
            invite_granted=invite_granted,
        )

    async def _contest_decision(
        self, user: User | None, contest: Contest, action: Action, *, environment: Environment | None = None,
    ) -> AccessDecision:
        """比赛权限唯一执行入口：拒绝统一映射为既有错误码，作用域收紧自动应用。"""
        return await require(
            self._contest_access,
            AccessRequest(
                actor=await self._actor_for(user),
                resource=contest,
                action=action,
                scope=Scope.contest(contest.id),
                environment=environment or await self._contest_environment(contest, user),
            ),
        )

    async def _contest_problem_gates(
        self, contest: Contest, user: User, problem_id: uuid.UUID,
        *, environment: Environment | None = None,
    ) -> frozenset[str]:
        decision = await self._ensure_problems_visible(contest, user, environment=environment)
        rows = await self.repo.list_contest_problems(
            contest.id, team_id=contest.team_id, problem_id=problem_id
        )
        gates = ProblemPolicy.distributed_gates(
            rows[0][1] if rows else None, full_access=decision.can(Capability.VIEW_ALL_PROBLEMS)
        )
        if gates is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        return gates

    async def run_problem_code(self, user: User, contest_id: uuid.UUID, problem_id: uuid.UUID, body):
        """比赛自测沿用比赛看题资格，无计分、无落库。"""
        contest = await self._get_contest(contest_id)
        gates = await self._contest_problem_gates(contest, user, problem_id)
        if self._self_test is None:
            raise RuntimeError("ContestService 未装配 SelfTestPort")
        grant = ProblemGrant(user.id, problem_id, Action.RUN, gates, contest.team_id)
        order = await self._self_test.create_order(user, problem_id, body, grant=grant)
        return await self._self_test.run_once(order, user.id)

    async def authorize_my_problem_submissions(
        self, user: User, contest_id: uuid.UUID, problem_id: uuid.UUID,
    ) -> bool:
        """题面与正式提交历史均可访问时，返回能否查看本人的赛前测试。"""
        contest = await self._get_contest(contest_id)
        environment = await self._contest_environment(contest, user)
        await self._contest_problem_gates(contest, user, problem_id, environment=environment)
        decision = await self._contest_decision(user, contest, Action.VIEW_SUBMISSIONS, environment=environment)
        return decision.can(Capability.MANAGE)

    async def editorial_grant(
        self, user: User | None, contest_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemGrant:
        """复用比赛题面授权；仅在比赛结束后授权当前题解读取请求。"""
        contest = await self._get_contest(contest_id)
        environment = await self._contest_environment(contest, user)
        decision = await self._contest_decision(user, contest, Action.VIEW_PROBLEMS, environment=environment)
        gates = await self._contest_problem_gates(contest, user, problem_id, environment=environment)
        if not decision.entry_visible(Action.VIEW_EDITORIAL):
            raise APIError(RESOURCE_STATE_CONFLICT, "比赛进行中，赛后开放题解", 409)
        return ProblemGrant(getattr(user, "id", None), problem_id, Action.VIEW, gates, contest.team_id)

    async def require_site_admin(self, user: User) -> None:
        """断言当前用户为比赛管理角色（管理后台列表入口用）。"""
        await require_site_admin(await self._actor_for(user))

    async def _can_manage(
        self, user: User | None, contest: Contest | None = None
    ) -> bool:
        """单个比赛的管理权限：委托 ContestPolicy（admin / 团队管理员 / 创建人）。"""
        if user is None:
            return False
        return await self._contest_policy.can_manage(
            await self._actor_for(user), contest
        )

    async def require_manage(self, user: User, contest_id: uuid.UUID, *, for_update: bool = False) -> Contest:
        contest = (await self.repo.lock(contest_id) if for_update else await self.repo.get_by_id(contest_id))
        if contest is None:
            raise APIError(RESOURCE_NOT_FOUND, "比赛不存在", 404)
        await require(
            self._contest_access,
            AccessRequest(
                actor=await self._actor_for(user),
                resource=contest,
                action=Action.MANAGE,
                scope=Scope.contest(contest.id),
                environment=await self._contest_environment(contest, user),
            ),
        )
        return contest

    async def _get_contest(self, contest_id: uuid.UUID) -> Contest:
        contest = await self.repo.get_by_id(contest_id)
        if contest is None:
            raise APIError(RESOURCE_NOT_FOUND, "比赛不存在", 404)
        return contest

    async def get_by_id(self, contest_id: uuid.UUID) -> Contest | None:
        """跨上下文只读入口：按 id 读取比赛（不抛 404，由调用方决定归属错误）。"""
        return await self.repo.get_by_id(contest_id)

    async def count_team_contests(self, team_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """团队空间管理端：批量统计各团队的团队比赛数。"""
        return await self.repo.count_team_contests(team_ids)

    async def _is_registered(self, contest: Contest, user: User) -> bool:
        registration = await self.repo.get_registration(contest.id, user.id)
        return registration is not None and registration.status == RegistrationStatus.REGISTERED

    async def _ensure_team_view(self, contest: Contest, user: User | None) -> None:
        """团队比赛封闭空间门（docs/contracts.md §3.1）：仅团队成员或全局 admin 可见。"""
        await self._contest_decision(user, contest, Action.VIEW)

    async def _submission_access(self, contest: Contest, user: User) -> AccessDecision:
        """提交列表与详情共享窗口与查看范围。"""
        return await self._contest_decision(user, contest, Action.VIEW_SUBMISSIONS)

    async def _ensure_problems_visible(
        self, contest: Contest, user: User, *, environment: Environment | None = None
    ) -> AccessDecision:
        """看题窗口（docs/contracts.md §9 第 2 条）：管理者随时可看；团队比赛限成员；
        赛前不开放，赛中仅报名者，赛后向所有登录用户开放（补题浏览）。"""
        return await self._contest_decision(
            user, contest, Action.VIEW_PROBLEMS, environment=environment
        )

    async def _has_team_role(
        self, user: User, team_id: uuid.UUID | None, *, level: str = "member"
    ) -> bool:
        """团队角色检查（团队比赛可见性 / 报名 / 管理权共用）：匿名恒 False。委托 Actor。"""
        if user is None or team_id is None:
            return False
        return await (await self._actor_for(user)).has_team_roles(
            team_id, level=level
        )