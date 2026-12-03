"""比赛域基座：端口装配、权限门控、可见性窗口与通用装配 helper。"""
from __future__ import annotations
import logging
import uuid
from datetime import datetime
from typing import Protocol
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.exceptions import APIError, AUTH_FORBIDDEN, PARAM_FORMAT_INVALID, RESOURCE_NOT_FOUND
from app.enums import (
    ContestType,
    ProblemVisibility,
    RegistrationStatus,

    RoleLevel,
    RuleType,
)
from app.services.access import Actor
from app.services.access.policies import ContestScopePolicy
from app.models.contest import Contest, ContestProblem
from app.models.problem import Problem
from app.models.user import User
from app.repositories.contest import (
    ContestRankingRepository,
    ContestRepository,
    ContestSubmissionQueryRepository,
)
from app.schemas.contest import (
    ContestSummary,
)
from app.services.ports import (
    ProblemDetailPort,
    SubmissionDetailPort,
    SubmissionDispatcher,
    TeamRolePort,
)
from app.services.roles import RoleService
from app.services.system_config import ConfigService
from app.utils.datetime import ensure_utc as _aware, utcnow as _now

logger = logging.getLogger(__name__)

class ContestSubmitter(Protocol):
    """判题上下文端口：比赛交题创建（消费方拥有接口，docs/architecture.md 依赖注入约定）。

    由 ContestService 构造注入（路由层经 app/api/deps.py 装配 SubmissionService），
    避免比赛上下文直接依赖判题服务实现。
    """

    async def create_contest_submission(
        self,
        user: object,
        *,
        contest_id: uuid.UUID,
        problem_id: uuid.UUID,
        language: str,
        code: str,
        after_contest: bool,
        rule_type: RuleType,
    ) -> object: ...

class ContestBase:
    def __init__(
        self,
        db: AsyncSession,
        *,
        submitter: ContestSubmitter | None = None,
        dispatcher: SubmissionDispatcher | None = None,
        problem_detail: ProblemDetailPort | None = None,
        submission_detail: SubmissionDetailPort | None = None,
        team_roles: TeamRolePort | None = None,
        config: ConfigService | None = None,
        contest_scope: ContestScopePolicy | None = None,
    ) -> None:
        self.db = db
        self.repo = ContestRepository(db)
        self._contest_scope = contest_scope or ContestScopePolicy()
        self.rankings = ContestRankingRepository(db)
        self.submissions = ContestSubmissionQueryRepository(db)
        self.config = config or ConfigService(db)
        self._submitter = submitter
        self._dispatcher = dispatcher
        self._problem_detail = problem_detail
        self._submission_detail = submission_detail
        self._team_roles = team_roles or RoleService(db)

    def _require_submitter(self) -> ContestSubmitter:
        if self._submitter is None:
            raise RuntimeError("ContestService 未装配 ContestSubmitter（请经 deps Provider 构造）")
        return self._submitter

    def _require_dispatcher(self) -> SubmissionDispatcher:
        if self._dispatcher is None:
            raise RuntimeError("ContestService 未装配 SubmissionDispatcher（请经 deps Provider 构造）")
        return self._dispatcher

    def _require_problem_detail(self) -> ProblemDetailPort:
        if self._problem_detail is None:
            raise RuntimeError("ContestService 未装配 ProblemDetailPort（请经 deps Provider 构造）")
        return self._problem_detail

    def _require_submission_detail(self) -> SubmissionDetailPort:
        if self._submission_detail is None:
            raise RuntimeError("ContestService 未装配 SubmissionDetailPort（请经 deps Provider 构造）")
        return self._submission_detail

    async def _is_contest_manager(self, user: User | None) -> bool:
        """比赛管理角色门（创建入口 / 管理后台列表）：admin。"""
        if user is None:
            return False
        return (await Actor.load(self.db, user)).is_admin

    async def require_manager(self, user: User) -> None:
        """断言当前用户为比赛管理角色（管理后台列表入口用）。"""
        if not await self._is_contest_manager(user):
            raise APIError(AUTH_FORBIDDEN, "无权限：需要管理角色", 403)

    async def list_manage(
        self, *, user: User, page: int, page_size: int, status: str | None,
        keyword: str | None = None,
        contest_type: ContestType | None = None,
    ) -> tuple[list[ContestSummary], int]:
        """管理视图：admin 全量比赛（contest_type 缺省 = 公开 + 团队全量），全部状态。"""
        owner_id = None if await self._is_contest_manager(user) else user.id
        rows, total = await self.repo.list_manage(
            page=page, page_size=page_size, status=status, keyword=keyword, owner_id=owner_id,
            contest_type=contest_type,
        )
        return await self._to_summaries(self.repo, rows), total

    async def _can_manage(self, user: User | None, contest: Contest | None = None) -> bool:
        """单个比赛的管理权限（单一所有权模型，docs/architecture.md §5）：admin 管理全站比赛；
        其余用户仅可管理本人创建的比赛；团队比赛由团队创建者 / 管理员管理。"""
        if user is None:
            return False
        if await self._is_contest_manager(user):
            return True
        if contest is None:
            return False
        if contest.contest_type == ContestType.TEAM and contest.team_id is not None:
            return await self._has_team_role(user, contest.team_id, level=RoleLevel.ADMIN)
        return user.id == contest.owner_id

    async def require_manage(self, contest_id: uuid.UUID, user: User) -> Contest:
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
        """团队比赛封闭空间门（docs/contracts.md §3.1）：
        仅团队成员或全局 admin 可见（非成员 2003）；全站比赛不设门。"""
        if contest.contest_type != ContestType.TEAM or contest.team_id is None:
            return
        if await self._is_contest_manager(user):
            return
        if not await self._has_team_role(user, contest.team_id):
            raise APIError(AUTH_FORBIDDEN, "非团队成员，无权查看该比赛", 403)

    async def _ensure_submissions_visible(self, contest: Contest, user: User) -> None:
        """提交记录窗口：比赛管理者（admin / 创建者）随时可见；团队比赛限团队成员
        （封闭空间，赛后亦不向非成员泄漏）；全站比赛期间对其他人隐藏，赛后向所有登录用户开放。"""
        if await self._can_manage(user, contest):
            return
        await self._ensure_team_view(contest, user)
        if _now() < _aware(contest.end_time):
            raise APIError(AUTH_FORBIDDEN, "比赛期间提交记录不可见，结束后开放查看", 403)

    async def _ensure_problems_visible(self, contest: Contest, user: User) -> None:
        """看题窗口（docs/contracts.md §9 第 2 条）：比赛管理者随时可看
        （编排 / 验题需要，与详情 can_view_problems 的 can_manage 口径一致）；
        团队比赛限团队成员（封闭空间）；其余用户赛前不开放，赛中仅报名者，
        赛后向全站比赛的所有登录用户开放（补题浏览）。"""
        await self._ensure_team_view(contest, user)
        if await self._can_manage(user, contest):
            return
        now = _now()
        if now < _aware(contest.start_time):
            raise APIError(AUTH_FORBIDDEN, "比赛尚未开始，题目不可见", 403)
        if now <= _aware(contest.end_time) and not await self._is_registered(contest, user):
            raise APIError(AUTH_FORBIDDEN, "未报名该比赛，比赛结束后可查看题目并补题", 403)

    async def _has_full_problem_access(self, contest: Contest, user: User) -> bool:
        """报名者与管理者可见比赛全部题目；其余查看者（赛后未报名）仅见公开题
        （私有题可被编排进比赛，不对未报名者泄漏）。"""
        return await self._is_registered(contest, user) or await self._can_manage(user, contest)

    async def _visible_problem_rows(
        self, contest: Contest, *, full_access: bool
    ) -> list[tuple[ContestProblem, Problem]]:
        rows = await self.repo.list_contest_problems(contest.id)
        if full_access:
            return rows
        return [(cp, problem) for cp, problem in rows if problem.visibility == ProblemVisibility.PUBLIC]

    @staticmethod
    def _validate_times(start: datetime, end: datetime, reg_start: datetime, reg_end: datetime) -> None:
        if _aware(start) >= _aware(end):
            raise APIError(PARAM_FORMAT_INVALID, "结束时间必须晚于开始时间", 400)
        if _aware(reg_start) > _aware(reg_end):
            raise APIError(PARAM_FORMAT_INVALID, "报名开始时间不能晚于报名截止时间", 400)
        if _aware(reg_end) > _aware(end):
            raise APIError(PARAM_FORMAT_INVALID, "报名截止不能晚于比赛结束", 400)

    async def _validate_problem_ids(
        self, user: User, problem_ids: list[uuid.UUID], *, team_id: uuid.UUID | None = None
    ) -> None:
        """编排候选校验：已发布且（全站公开 或 本人私有）题目（docs/contracts.md §9）。

        team_id 非 None（团队比赛）时额外放开本团队题目；
        全站编排一律排除团队题目（团队是封闭空间，docs/contracts.md §6）。
        """
        seen: list[uuid.UUID] = []
        for pid in problem_ids:
            if pid not in seen:
                seen.append(pid)
        found = await self.repo.list_arrangeable(user.id, seen, team_id=team_id)
        if len(found) != len(seen):
            raise APIError(PARAM_FORMAT_INVALID, "题目未发布或不可见，不可加入比赛", 400)

    @staticmethod
    def _build_summary(
        contest: Contest, counts: dict[uuid.UUID, int], problems: dict[uuid.UUID, int]
    ) -> ContestSummary:
        return ContestSummary(
            id=contest.id,
            title=contest.title,
            description=contest.description,
            logo=contest.logo,
            contest_type=contest.contest_type,
            rule_type=contest.rule_type,
            start_time=contest.start_time,
            end_time=contest.end_time,
            register_start_time=contest.register_start_time,
            register_end_time=contest.register_end_time,
            freeze_time=contest.freeze_time,
            board_frozen=contest.board_frozen,
            status=contest.status,
            problem_count=problems.get(contest.id, 0),
            registered_count=counts.get(contest.id, 0),
            created_at=contest.created_at,
            updated_at=contest.updated_at,
        )

    @staticmethod
    async def _to_summaries(repo: ContestRepository, contests: list[Contest]) -> list[ContestSummary]:
        """列表页批量装配：页内全部比赛共 2 条聚合查询（逐行调用 _to_summary 是 2N 条的 N+1）。"""
        ids = [c.id for c in contests]
        counts = await repo.count_registrations(ids)
        problems = await repo.count_problems(ids)
        return [ContestBase._build_summary(c, counts, problems) for c in contests]

    @staticmethod
    async def _to_summary(repo: ContestRepository, contest: Contest) -> ContestSummary:
        counts = await repo.count_registrations([contest.id])
        problems = await repo.count_problems([contest.id])
        return ContestBase._build_summary(contest, counts, problems)

    async def _has_team_role(
        self, user: User, team_id: uuid.UUID | None, *, level: str = "member"
    ) -> bool:
        """团队角色检查（团队比赛可见性 / 报名 / 管理权共用）：匿名恒 False。委托 TeamService。"""
        if user is None or team_id is None:
            return False
        return await self._team_roles.has_team_roles(user, team_id, level=level)
