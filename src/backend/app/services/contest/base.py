"""比赛域基座：端口装配、权限门控、可见性窗口与通用装配 helper。"""
from __future__ import annotations
import logging
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.exceptions import APIError, AUTH_FORBIDDEN, RESOURCE_NOT_FOUND
from app.enums import (
    RegistrationStatus,
)
from app.access import Action, Actor, Environment
from app.access import ContestPolicy, ContestScopePolicy
from app.access import require
from app.models.contest import Contest
from app.models.user import User
from app.repositories.contest import ContestRepository
from app.repositories.contest_ranking import ContestRankingRepository
from app.repositories.contest_submission import ContestSubmissionQueryRepository
from app.repositories.contest_lifecycle import ContestLifecycleRepository
from app.access.ports import TeamRolePort
from app.services.ports import (
    ContestSubmissionPort,
    ProblemDetailPort,
    SubmissionDetailPort,
    SubmissionDispatchPort,
)
from app.services.roles import RoleService
from app.services.system_config import ConfigService
from app.utils.datetime import utcnow as _now

logger = logging.getLogger(__name__)


class ContestBase:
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
    ) -> None:
        self.db = db
        self.role_service = RoleService(db)
        self.repo = ContestRepository(db)
        self.lifecycle = ContestLifecycleRepository(db)
        self._contest_policy = ContestPolicy()
        self._actor: Actor | None = None
        self._actor_user_id: uuid.UUID | None = None
        self._contest_scope = contest_scope or ContestScopePolicy()
        self.rankings = ContestRankingRepository(db)
        self.submissions = ContestSubmissionQueryRepository(db)
        self.config = config or ConfigService(db)
        self._submitter = submitter
        self._dispatcher = dispatcher
        self._problem_detail = problem_detail
        self._submission_detail = submission_detail
        self._team_roles = team_roles or RoleService(db)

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

    async def _contest_actor(self, user: User | None) -> Actor:
        """同一请求内复用 Actor（比赛管理权与团队角色都走 Actor 缓存）。"""
        user_id = getattr(user, "id", None)
        if self._actor is None or self._actor_user_id != user_id:
            self._actor = await Actor.load(user, global_roles=self.role_service, team_roles=self._team_roles)
            self._actor_user_id = user_id
        return self._actor

    async def _is_site_admin(self, user: User | None) -> bool:
        """比赛管理角色门（创建入口 / 管理后台列表）：admin。"""
        if user is None:
            return False
        return (await self._contest_actor(user)).is_admin

    async def _contest_environment(self, contest: Contest, user: User | None) -> Environment:
        registered = await self._is_registered(contest, user) if user is not None else False
        return Environment.for_contest(
            contest.status,
            now=_now(),
            registered=registered,
            frozen=bool(contest.board_frozen),
        )

    async def _contest_decision(self, user: User | None, contest: Contest, action: Action):
        """比赛权限唯一执行入口：拒绝统一映射为既有错误码。"""
        return await require(
            self._contest_policy,
            await self._contest_actor(user),
            contest,

            await self._contest_environment(contest, user),
            action,
        )

    async def require_site_admin(self, user: User) -> None:
        """断言当前用户为比赛管理角色（管理后台列表入口用）。"""
        if not await self._is_site_admin(user):
            raise APIError(AUTH_FORBIDDEN, "无权限：需要管理角色", 403)


    async def _can_manage(self, user: User | None, contest: Contest | None = None) -> bool:
        """单个比赛的管理权限：委托 ContestPolicy（admin / 团队管理员 / 创建人）。"""
        if user is None:
            return False
        return await self._contest_policy.can_manage(
            await self._contest_actor(user), contest
        )

    async def require_manage(self, user: User, contest_id: uuid.UUID) -> Contest:
        contest = await self.repo.get_by_id(contest_id)
        if contest is None:
            raise APIError(RESOURCE_NOT_FOUND, "比赛不存在", 404)
        if not await self._can_manage(user, contest):
            raise APIError(AUTH_FORBIDDEN, "无权限管理该比赛", 403)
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

    async def _ensure_submissions_visible(self, contest: Contest, user: User) -> None:
        """提交记录窗口：管理者随时可见；团队比赛限成员；赛后向所有登录用户开放。"""
        await self._contest_decision(user, contest, Action.LIST)

    async def _ensure_problems_visible(self, contest: Contest, user: User) -> None:
        """看题窗口（docs/contracts.md §9 第 2 条）：管理者随时可看；团队比赛限成员；
        赛前不开放，赛中仅报名者，赛后向所有登录用户开放（补题浏览）。"""
        await self._contest_decision(user, contest, Action.VIEW_PROBLEMS)








    async def _has_team_role(
        self, user: User, team_id: uuid.UUID | None, *, level: str = "member"
    ) -> bool:
        """团队角色检查（团队比赛可见性 / 报名 / 管理权共用）：匿名恒 False。委托 TeamService。"""
        if user is None or team_id is None:
            return False
        return await self._team_roles.has_team_roles(user, team_id, level=level)
