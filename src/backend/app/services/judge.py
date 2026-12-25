"""判题域服务：提交创建、历史查询、详情、用户自测。"""
from __future__ import annotations

import uuid
from datetime import datetime
from dataclasses import dataclass
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import (
    ProblemStatus,
    RuleType,
    SubmissionContextType,
    SubmissionStatus,
    SubmitType,
)
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    PARAM_FORMAT_INVALID,
    RATE_LIMITED,
    RATE_SEND_TOO_FREQUENT,
    RESOURCE_NOT_FOUND,
    SYSTEM_UPSTREAM_FAILURE,
)
from app.core.redis import JUDGE_COOLDOWN_KEY_PREFIX, JUDGE_SELFTEST_KEY_PREFIX, get_redis
from app.models.judge import SandboxConfig, Submission
from app.models.problem import Problem, language_choices

from app.repositories.sandbox_config import SandboxConfigRepository
from app.repositories.submission import SubmissionRepository
from app.repositories.test_case import TestCaseRepository
from app.repositories.user import UserRepository
from app.rpc.judge_gateway import (
    GatewayBusyError,
    GatewayTimeoutError,
    GatewayUnavailableError,
    commit_and_dispatch,
)
from app.rpc.internal import dispatch_run_code, has_judge_capacity
from app.schemas.judge import (
    AdminSubmissionItem,
    ProblemSubmissionItem,
    SelfTestRequest,
    SelfTestResultOut,
    SubmissionBrief,
    SubmissionCreate,
    SubmissionCreatedResponse,
    SubmissionDetailOut,
    SubmissionQuery,
    SubmissionSummary,
    TeamSetSubmissionRow,
    TestCaseResult,
    VerifyRequest,
)
from app.schemas.problem import VerificationInitOut
from app.services.problem import (
    attach_verification_code,

    get_pending_verification,
    get_problem,
    judged_case_ids,
    judged_spj_key,
    list_judged_cases,
)
from app.access import (
    SubmissionPolicy,
    AccessRequest,
    Action,

    Environment,
    PolicySet,
    ProblemGrant,
    ProblemPolicy,
    require,
)
from app.services.roles import RoleService
from app.services.actor_scope import ActorScope
from app.services.ports import (
    ContestHistoryAccessPort,
    JudgeCapacityPort,
    ProblemDetailPort,
    ProblemVerificationPort,
    SubmissionDispatchPort,
)
from app.services.system_config import ConfigService


def _check_language(scope: str | list, language: str) -> None:
    if language not in language_choices(scope):
        raise APIError(PARAM_FORMAT_INVALID, "本题不允许使用该语言", 400)


def _check_standard(problem: Problem, language: str) -> None:
    _check_language(problem.allowed_languages, language)
    # Self-tests and verification are language-agnostic. Scored runs require a
    # matching standard so printing text cannot bypass the final database check.
    if language == "sqlite" and problem.sqlite_standards is None:
        raise APIError(PARAM_FORMAT_INVALID, "本题尚未用 SQLite 验题并生效", 400)


# 自测冷却 Redis Key（docs/operations.md Redis 约定；存在即冷却中）


@dataclass(frozen=True)
class SelfTestOrder:
    """已校验的自测派发载荷：api 层据此调用 dispatch_run_code。

    limit 基准取题目 time_limit_ms / memory_limit_mb（系统基准），
    换算由网关侧 resolve_limits 完成；max_concurrent 来自 sandbox 域系统配置。
    """

    problem_id: uuid.UUID
    language: str
    code: bytes
    stdin_data: bytes
    problem: object
    sandbox_config: SandboxConfig | None
    cooldown_seconds: int
    max_concurrent: int


class SelfTestService(ActorScope):
    """用户自测（轻量代码运行）：语言白名单、题目可见性、冷却与并发配置。"""

    def __init__(self, db: AsyncSession, *, config: ConfigService | None = None) -> None:
        self.db = db
        self.config_service = config or ConfigService(db)
        self.sandbox_configs = SandboxConfigRepository(db)
        self.org_roles = RoleService(db)
        self._init_actor_scope(
            global_roles=self.org_roles,
            org_roles=self.org_roles,
        )

    async def create_order(
        self,
        user: object,
        problem_id: uuid.UUID,
        body: SelfTestRequest,
        *,
        grant: ProblemGrant | None = None,
        invite_authorized: bool = False,
    ) -> SelfTestOrder:
        """校验并组装自测派发载荷：404 / 403（可见性）/ 1001（语言白名单）。

        grant 供团队空间等引用上下文使用。仅验题邀请已校验的 API 可设 invite_authorized，
        允许对受邀的草稿题自测，不改变题目详情、题解或提交权限。
        """
        problem = await get_problem(self.db, problem_id)
        # 可见性统一走 ProblemPolicy；题单 / 比赛 / 团队上下文经各自门控后由请求内授权放行。
        if not invite_authorized:
            await require(
                PolicySet(ProblemPolicy()),
                AccessRequest(
                    actor=await self._actor_for(user),
                    resource=problem,
                    action=Action.VIEW,
                    environment=grant.environment(user, problem_id, Action.RUN) if grant else Environment.empty(),
                ),
            )
        if invite_authorized:
            _check_language(problem.pending_languages or problem.allowed_languages, body.language)
        elif (problem.pending_languages and body.language not in language_choices(problem.allowed_languages)
                and body.language in language_choices(problem.pending_languages)):
            await require(PolicySet(ProblemPolicy()), AccessRequest(
                actor=await self._actor_for(user), resource=problem, action=Action.MANAGE,
            ))
        else:
            _check_language(problem.allowed_languages, body.language)
        config = await self.sandbox_configs.get_by_language(body.language)
        if config is None or not config.is_enabled:
            raise APIError(PARAM_FORMAT_INVALID, "语言不在白名单或已禁用", 400)
        content = problem
        stdin = body.input
        if stdin is None and body.language == "sqlite" and problem.samples:
            stdin = problem.samples[0].get("input")
        return SelfTestOrder(
            problem_id=problem.id,
            language=body.language,
            code=body.code.encode("utf-8"),
            stdin_data=(stdin or "").encode("utf-8"),
            problem=content,
            sandbox_config=config,
            cooldown_seconds=int(
                await self.config_service.get_value("sandbox", "sandbox.cooldown_seconds", 2)
            ),
            max_concurrent=int(
                await self.config_service.get_value("sandbox", "sandbox.judge_concurrency", 8)
            ),
        )

    async def try_claim_cooldown(self, order: SelfTestOrder, user_id: uuid.UUID) -> bool:
        """按 user+problem 认领自测冷却槽（SETNX + TTL）；False 表示冷却中。"""
        r = get_redis()
        key = f"{JUDGE_SELFTEST_KEY_PREFIX}{user_id}:{order.problem_id}"
        return bool(await r.set(key, "1", nx=True, ex=max(1, order.cooldown_seconds)))

    async def release_cooldown(self, order: SelfTestOrder, user_id: uuid.UUID) -> None:
        """派发失败时释放冷却槽，避免用户为失败的请求买单。"""
        await get_redis().delete(f"{JUDGE_SELFTEST_KEY_PREFIX}{user_id}:{order.problem_id}")

    async def run_once(self, order: SelfTestOrder, user_id: uuid.UUID) -> SelfTestResultOut:
        """执行一次自测运行：冷却认领 → 网关派发 → 失败释放冷却并转业务错误。

        三个 run-code 端点（题目 / 团队题库 / 团队题单）共用，门控由调用方完成。
        """
        if not await self.try_claim_cooldown(order, user_id):
            raise APIError(RATE_SEND_TOO_FREQUENT, "操作过于频繁，请稍后再试", 429)
        try:
            outcome = await dispatch_run_code(
                problem=order.problem,
                sandbox_config=order.sandbox_config,
                language=order.language,
                code=order.code,
                stdin_data=order.stdin_data,
                max_concurrent=order.max_concurrent,
            )
        except GatewayUnavailableError as exc:
            await self.release_cooldown(order, user_id)
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "暂无在线判题节点，请稍后重试", 502) from exc
        except GatewayBusyError as exc:
            await self.release_cooldown(order, user_id)
            raise APIError(RATE_LIMITED, "全局判题并发已达上限，请稍后重试", 429) from exc
        except GatewayTimeoutError as exc:
            await self.release_cooldown(order, user_id)
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "沙箱执行超时，请稍后重试", 502) from exc
        return SelfTestResultOut(
            status=outcome.status,
            output=outcome.output.decode("utf-8", errors="replace"),
            error_message=outcome.error_message,
            time_used_ms=outcome.time_used_ms,
            memory_used_kb=outcome.memory_used_kb,
        )


class GatewaySubmissionDispatcher:
    """提交收尾适配器：先 commit 持久化，再派发判题作业（判题 rpc 在业务侧的唯一触点）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def dispatch(self, submission: Submission) -> None:
        await commit_and_dispatch(self.db, submission)

    async def has_capacity(self, max_concurrent: int) -> bool:
        """全局判题并发门（JudgeCapacityPort）：无在线节点时保持 pending 不拒单。"""
        return await has_judge_capacity(max_concurrent)


class SubmissionService(ActorScope):
    def __init__(
        self,
        db: AsyncSession,
        *,
        verification: ProblemVerificationPort | None = None,
        dispatcher: SubmissionDispatchPort | None = None,
        config: ConfigService | None = None,
        capacity: JudgeCapacityPort | None = None,
    ) -> None:
        self.db = db
        self.submissions = SubmissionRepository(db)
        self.test_cases = TestCaseRepository(db)
        self.sandbox_configs = SandboxConfigRepository(db)
        self.users = UserRepository(db)
        self.org_roles = RoleService(db)
        self._problem_policy = ProblemPolicy()
        self._init_actor_scope(
            global_roles=self.org_roles,
            org_roles=self.org_roles,
        )
        self._verification = verification
        self._dispatcher = dispatcher
        self._config = config
        self._capacity = capacity

    def _require_dispatcher(self) -> SubmissionDispatchPort:
        if self._dispatcher is None:
            raise RuntimeError("SubmissionService 未装配 SubmissionDispatchPort（请经 deps Provider 构造）")
        return self._dispatcher

    def _require_verification(self) -> ProblemVerificationPort:
        if self._verification is None:
            raise RuntimeError("SubmissionService 未装配 ProblemVerificationPort（请经 deps Provider 构造）")
        return self._verification

    async def _validate_language(self, language: str) -> None:
        """语言白名单 + 启用状态（docs/contracts.md §10.7 提交校验）。"""
        if not language or len(language) > 32:
            raise APIError(PARAM_FORMAT_INVALID, "语言不在白名单或已禁用", 400)
        config = await self.sandbox_configs.get_by_language(language)
        if config is None or not config.is_enabled:
            raise APIError(PARAM_FORMAT_INVALID, "语言不在白名单或已禁用", 400)

    async def validate_language_filter(self, language: str | None) -> None:
        """列表筛选语言校验：与交题共用白名单 / 启用状态口径。"""
        if language:
            await self._validate_language(language)

    async def get_submission_brief(self, submission_id: uuid.UUID) -> SubmissionBrief | None:
        """跨域只读：提交最小信息（归属 / 类型鉴权用，不加载代码与结果）。"""
        submission = await self.submissions.get_by_id(submission_id)
        if submission is None:
            return None
        return SubmissionBrief(
            context_type=submission.context_type,
            context_team_id=submission.context_team_id,
            id=submission.id,
            user_id=submission.user_id,
            problem_id=submission.problem_id,
            submit_type=SubmitType(submission.submit_type),
            contest_id=submission.contest_id,
        )

    async def build_detail_by_id(self, submission_id: uuid.UUID) -> SubmissionDetailOut | None:
        """跨域只读：按 id 装配提交详情（访问控制由调用方完成）。"""
        submission = await self.submissions.get_by_id(submission_id)
        if submission is None:
            return None
        return await self.build_detail(submission)

    async def list_team_set_summaries(
        self,
        *,
        team_id: uuid.UUID,
        problem_ids: list[uuid.UUID],
        user_ids: list[uuid.UUID],
        status: SubmissionStatus | None,
        language: str | None,
        problem_id: uuid.UUID | None,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[TeamSetSubmissionRow], int]:
        """团队题单提交记录（练习口径：题单题目 × 在册成员，排除比赛 / 验题）。

        只读装配为判题域 DTO，避免把提交 / 用户 ORM 暴露给题单域。
        """
        rows, total = await self.submissions.list_for_team_set(
            team_id=team_id,
            problem_ids=problem_ids,
            user_ids=user_ids,
            status=status,
            language=language,
            problem_id=problem_id,
            keyword=keyword,
            page=page,
            page_size=page_size,
        )
        return [
            TeamSetSubmissionRow(
                id=submission.id,
                user_id=user.id,
                nickname=user.nickname,
                avatar_url=user.avatar_url,
                problem_id=submission.problem_id,
                language=submission.language,
                status=SubmissionStatus(submission.status),
                score=submission.score,
                time_used_ms=submission.time_used_ms,
                memory_used_kb=submission.memory_used_kb,
                created_at=submission.created_at,
            )
            for submission, user in rows
        ], total

    async def team_member_problem_scores(
        self,
        *,
        team_id: uuid.UUID,
        problem_ids: list[uuid.UUID],
        user_ids: list[uuid.UUID],
    ) -> dict[tuple[uuid.UUID, uuid.UUID], int]:
        """团队题单排行榜：按（成员, 题目）最高分（练习口径）。"""
        return await self.submissions.team_member_problem_scores(
            team_id=team_id,
            problem_ids=problem_ids,
            user_ids=user_ids,
        )

    async def _acquire_slot(self, user: object, problem_id: uuid.UUID) -> str | None:
        """提交前置频控：全局并发上限（4002）→ user+problem 冷却（4001）。

        未装配配置 / 容量端口的直接构造场景跳过（测试与脚本），生产由 deps 注入。
        """
        if self._config is None:
            return None
        if self._capacity is not None:
            max_concurrent = int(
                await self._config.get_value("sandbox", "sandbox.judge_concurrency", 8)
            )
            if not await self._capacity.has_capacity(max_concurrent):
                raise APIError(RATE_LIMITED, "全局判题并发已达上限，请稍后重试", 429)
        cooldown = int(
            await self._config.get_value("sandbox", "sandbox.cooldown_seconds", 2)
        )
        if cooldown <= 0:
            return None
        key = f"{JUDGE_COOLDOWN_KEY_PREFIX}{getattr(user, 'id', None)}:{problem_id}"
        if not await get_redis().set(key, "1", nx=True, ex=max(1, cooldown)):
            raise APIError(RATE_SEND_TOO_FREQUENT, "提交过于频繁，请稍后再试", 429)
        return key

    async def _release_slot(self, key: str | None) -> None:
        """创建失败时释放冷却槽，避免用户为失败请求买单。"""
        if key:
            await get_redis().delete(key)

    async def create(
        self, user: object, body: SubmissionCreate, *, grant: ProblemGrant | None = None,
        homework_id: uuid.UUID | None = None,
        is_late: bool = False,
        context_type: str | None = None,
        context_org_id: uuid.UUID | None = None,
        context_team_id: uuid.UUID | None = None,
    ) -> Submission:
        await self._validate_language(body.language)
        problem = await get_problem(self.db, body.problem_id)
        if problem.status != ProblemStatus.PUBLISHED:
            raise APIError(AUTH_FORBIDDEN, "题目未发布，不可提交", 403)
        # 题库直提门控：可见性统一走 ProblemPolicy；题单 / 比赛 / 团队上下文由请求内授权放行。
        await require(
            PolicySet(ProblemPolicy()),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=problem,
                action=Action.VIEW,
                environment=grant.environment(
                    user, body.problem_id, Action.SUBMIT, team_id=context_team_id, homework_id=homework_id,
                ) if grant else Environment.empty(),
            ),
        )
        _check_standard(problem, body.language)
        # 提交来源上下文（与 submit_type 正交，docs/contracts.md §10）：调用方未显式给出时
        # 按题目归属推导（全站 / 组织）；团队空间 / 团队赛由调用方显式传 team context。
        if grant and grant.personal:
            context_type = SubmissionContextType.PERSONAL
        elif context_type is None:
            if problem.org_id is not None:
                context_type = SubmissionContextType.ORG
                context_org_id = problem.org_id
            else:
                context_type = SubmissionContextType.GLOBAL
        slot = await self._acquire_slot(user, body.problem_id)
        try:
            submission = Submission(
                user_id=user.id,
                problem_id=body.problem_id,
                problem_title_snapshot=problem.title,
                language=body.language,
                code=body.code,
                submit_type=SubmitType.HOMEWORK if homework_id else SubmitType.PRACTICE,
                homework_id=homework_id,
                is_late=is_late,
                status=SubmissionStatus.PENDING,
                context_type=context_type,
                context_org_id=context_org_id,
                context_team_id=context_team_id,
            )
            return await self.submissions.create(submission)
        except Exception:
            await self._release_slot(slot)
            raise

    async def create_and_dispatch(
        self, user: object, body: SubmissionCreate, *, grant: ProblemGrant | None = None,
    ) -> SubmissionCreatedResponse:
        """题库直提收尾：创建提交 → commit → 派发（判题链路唯一入口）。"""
        submission = await self.create(user, body, grant=grant)
        await self._require_dispatcher().dispatch(submission)
        return SubmissionCreatedResponse(
            submission_id=str(submission.id), status=submission.status
        )

    async def verify_problem(
        self, user: object, problem_id: uuid.UUID, body: VerifyRequest
    ) -> SubmissionCreatedResponse | VerificationInitOut:
        """验题统一入口：携带代码 = 创建验题提交并派发；否则发起验题并返回邀请信息。"""
        if body.code is not None:
            submission = await self.create_verify_submission(user, problem_id, body)
            await self._require_dispatcher().dispatch(submission)
            return SubmissionCreatedResponse(
                submission_id=str(submission.id), status=submission.status
            )
        return await self._require_verification().init_verification(
            user, problem_id, body.invite_expires_hours
        )

    async def create_contest_submission(
        self,
        user: object,
        *,
        contest_id: uuid.UUID,
        problem_id: uuid.UUID,
        language: str,
        code: str,
        contest_phase: str,
        rule_type: RuleType,
        virtual_session_id: uuid.UUID | None = None,
        submitted_at: datetime | None = None,
        context_type: str = SubmissionContextType.GLOBAL,
        context_org_id: uuid.UUID | None = None,
        context_team_id: uuid.UUID | None = None,
    ) -> Submission:
        """比赛提交（docs/contracts.md §9 统一入口）：窗口 / 报名 / 存在性校验由比赛服务完成。

        赛制与补题标记在创建时由比赛上下文经命令参数快照进提交行
        （submissions.rule_type / contest_phase），判题计分按快照派生；
        判题上下文不回查比赛模型（docs/architecture.md 上下文协作）。
        提交来源上下文随比赛归属传入（团队赛 → team，公开赛 → global）。
        """
        await self._validate_language(language)
        problem = await get_problem(self.db, problem_id)
        if problem.status != ProblemStatus.PUBLISHED:
            raise APIError(AUTH_FORBIDDEN, "题目未发布，不可提交", 403)
        _check_standard(problem, language)
        slot = await self._acquire_slot(user, problem_id)
        try:
            submission = Submission(
                user_id=user.id,
                problem_id=problem_id,
                problem_title_snapshot=problem.title,
                language=language,
                code=code,
                submit_type=SubmitType.CONTEST,
                contest_id=contest_id,
                rule_type=rule_type,
                contest_phase=contest_phase,
                virtual_session_id=virtual_session_id,
                created_at=submitted_at,
                status=SubmissionStatus.PENDING,
                context_type=context_type,
                context_org_id=context_org_id,
                context_team_id=context_team_id,
            )
            return await self.submissions.create(submission)
        except Exception:
            await self._release_slot(slot)
            raise

    async def list_for_user(self, user: object, query: SubmissionQuery) -> tuple[list[Submission], int]:
        return await self.submissions.list_for_user(
            user.id, query.problem_id, query.status, query.page, query.page_size,
        )

    async def list_summaries(self, user: object, query: SubmissionQuery) -> tuple[list[SubmissionSummary], int]:
        """本人提交历史摘要。"""
        rows, total = await self.list_for_user(user, query)
        return [SubmissionSummary.model_validate(row) for row in rows], total

    async def list_verification_summaries(
        self, user, problem_id: uuid.UUID, invite_token: str | None,
        page: int, page_size: int,
    ) -> tuple[list[SubmissionSummary], int]:
        """本题本人验题历史（不以链接访问时间推断验题轮次）。"""
        await self._require_verification().authorize_verify_submission(user, problem_id, invite_token)
        rows, total = await self.submissions.list_for_verification(user.id, problem_id, page, page_size)
        return [SubmissionSummary.model_validate(row) for row in rows], total

    async def list_contest_summaries(
        self, user, contest_id: uuid.UUID, problem_id: uuid.UUID,
        page: int, page_size: int, *, include_pre: bool,
    ) -> tuple[list[SubmissionSummary], int]:
        """由已验证比赛上下文的调用方查询本场本人提交。"""
        rows, total = await self.submissions.list_for_contest(
            user.id, contest_id, problem_id, page, page_size, include_pre=include_pre,
        )
        return [SubmissionSummary.model_validate(row) for row in rows], total

    async def list_admin_summaries(
        self, *, submit_type: str | None, user_id: uuid.UUID | None,
        problem_id: uuid.UUID | None, status: str | None, language: str | None,
        submission_id: uuid.UUID | None = None, problem_prefix: str | None = None,
        submission_prefix: str | None = None, contest_title: str | None = None,
        source_name: str | None = None,
        problem_scope: str | None, keyword: str | None, page: int, page_size: int,
    ) -> tuple[list[AdminSubmissionItem], int]:
        """全站提交面板（admin 专用，docs/contracts.md §12）：跨题目 / 跨用户，
        submit_type / user_id / problem_id / status / language / problem_scope 精确过滤，
        keyword 模糊匹配昵称。"""
        rows, total = await self.submissions.list_all_for_admin(
            submit_type=submit_type, user_id=user_id, problem_id=problem_id,
            submission_id=submission_id, problem_prefix=problem_prefix,
            submission_prefix=submission_prefix, contest_title=contest_title, source_name=source_name,
            status=status, language=language, problem_scope=problem_scope,
            keyword=keyword, page=page, page_size=page_size,
        )
        return [
            AdminSubmissionItem(
                id=row.submission.id,
                problem_id=row.submission.problem_id,
                problem_title=row.problem_title,
                problem_scope=row.problem_scope,
                contest_title=row.contest_title,
                rule_type=row.submission.rule_type,
                contest_phase=row.submission.contest_phase,
                homework_title=row.homework_title,
                is_late=row.submission.is_late,
                team_name=row.team_name,
                org_name=row.org_name,
                user_id=row.submission.user_id,
                nickname=row.user.nickname,
                language=row.submission.language,
                submit_type=row.submission.submit_type,
                status=row.submission.status,
                score=row.submission.score,
                time_used_ms=row.submission.time_used_ms,
                memory_used_kb=row.submission.memory_used_kb,
                created_at=row.submission.created_at,
            )
            for row in rows
        ], total

    async def list_problem_summaries(
        self, user: object, problem_id: uuid.UUID, status: str | None, keyword: str | None,
        language: str | None, submit_type: str | None, page: int, page_size: int,
    ) -> tuple[list[ProblemSubmissionItem], int]:
        """题目全员提交（题目管理视角：创建者与管理角色，docs/contracts.md §10）。

        keyword 模糊匹配提交人昵称；language / submit_type 精确匹配。
        """
        problem = await get_problem(self.db, problem_id)
        await require(
            PolicySet(self._problem_policy),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=problem,
                action=Action.MANAGE,
            ),
        )
        actor = await self._actor_for(user)
        access = SubmissionPolicy.management_filter(site_admin=actor.is_admin, viewer_id=user.id)
        rows, total = await self.submissions.list_for_problem(
            problem_id, status, keyword, language, submit_type, page, page_size,
            access=access,
        )
        return [
            ProblemSubmissionItem(
                can_view_code=access.can_view_code(submission.user_id),
                id=submission.id,
                user_id=submission.user_id,
                nickname=user_row.nickname,
                language=submission.language,
                submit_type=submission.submit_type,
                status=submission.status,
                score=submission.score,
                time_used_ms=submission.time_used_ms,
                memory_used_kb=submission.memory_used_kb,
                created_at=submission.created_at,
            )
            for submission, user_row in rows
        ], total

    async def get_problem_submission_detail(
        self, user: object, problem_id: uuid.UUID, submission_id: uuid.UUID,
    ) -> SubmissionDetailOut:
        """题目管理视角的提交详情（统一入口）：管理权限 + 归属校验后复用统一装配。"""
        problem = await get_problem(self.db, problem_id)
        await require(
            PolicySet(self._problem_policy),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=problem,
                action=Action.MANAGE,
            ),
        )
        actor = await self._actor_for(user)
        submission = await self.submissions.get_problem_management_submission(
            problem_id, submission_id,
            access=SubmissionPolicy.management_filter(site_admin=actor.is_admin, viewer_id=user.id),
        )
        if submission is None:
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        return await self.build_detail(submission)

    async def get_status(self, user_id: uuid.UUID, submission_id: uuid.UUID) -> SubmissionStatus:
        status = await self.submissions.owned_status(submission_id, user_id)
        if status is None:
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        return SubmissionStatus(status)

    async def _owned_title_visible(
        self, user: object, submission: Submission, problems: ProblemDetailPort,
        contests: ContestHistoryAccessPort, invite_token: str | None,
    ) -> bool:
        """题名可见不等于个人练习授权；当前上下文只放行题名这一字段。"""
        problem_id = submission.problem_id
        if problem_id in await problems.practice_routes(user, {problem_id}):
            return True
        try:
            if submission.submit_type == SubmitType.VERIFY:
                # 不记录邀请凭证：每次由请求携带并重新验证，失效后仅保留本人代码及结果。
                await self._require_verification().authorize_verify_submission(user, problem_id, invite_token)
                return True
            if submission.submit_type == SubmitType.CONTEST and submission.contest_id is not None:
                # 使用提交持久化的原比赛，而不是请求任意指定的比赛来源。
                await contests.authorize_my_problem_submissions(user, submission.contest_id, problem_id)
                return True
        except APIError as exc:
            if exc.code not in (AUTH_FORBIDDEN, RESOURCE_NOT_FOUND):
                raise
        return False

    async def get_detail(
        self, user: object, submission_id: uuid.UUID, problems: ProblemDetailPort,
        *, contests: ContestHistoryAccessPort, invite_token: str | None = None,
    ) -> SubmissionDetailOut:
        submission = await self.submissions.owned(submission_id, user.id)
        if submission is None:
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        readable = await self._owned_title_visible(user, submission, problems, contests, invite_token)
        return await self.build_detail(submission, show_title=readable, allow_locked_snapshot=True)

    async def build_detail(
        self, submission: Submission, *, show_title: bool = True, allow_locked_snapshot: bool = False,
    ) -> SubmissionDetailOut:
        """装配提交详情（含代码、逐测试点明细；访问控制由调用方完成）。

        测试点按判定集（active_case_ids；验题提交优先暂存集）列表顺序展示，
        与派发执行顺序及测试点编辑页一致；结果行主键为随机 UUID，
        按 id 排序会乱序（回归修复）。sort_order 列在纯调序后可能滞后，
        不作为排序依据；不在集合内的历史行（测试点已被替换 / 删除）按落库顺序排尾。
        """
        results = await self.submissions.list_case_results(submission.id)
        detail = SubmissionDetailOut.model_validate(submission)
        detail.nickname = (await self.users.get_nicknames([submission.user_id])).get(submission.user_id)
        detail.locked = not show_title
        # 所有经授权的详情使用同一历史题名；失权快照仅限已确认本人归属的入口。
        if (show_title or allow_locked_snapshot) and submission.problem_title_snapshot is not None:
            detail.problem_title = submission.problem_title_snapshot
        # 未能安全迁移的旧行保持 NULL，永不回源当前题名。
        if not results:
            return detail
        position_by_case = await self._judged_case_position(submission)
        results.sort(key=lambda r: position_by_case.get(r.test_case_id, len(position_by_case)))
        case_ids = [r.test_case_id for r in results if r.test_case_id]
        # Hidden SQL case names may describe the data. Expose only their ordinal.
        if submission.language == "sqlite" and submission.submit_type != SubmitType.VERIFY:
            name_by_id = {cid: str(i) for i, cid in enumerate(case_ids, start=1)}
        else:
            name_by_id = await self.test_cases.get_names(case_ids)
        # 运行输出不保存、不在详情回传（docs/contracts.md §10.2）：历史上已写 MinIO
        # 的对象也不再读取，避免详情请求被单点 5MB × N 的巨型 JSON 打爆内存。
        cases = [
            TestCaseResult(
                id=r.id,
                case_name=name_by_id.get(r.test_case_id),
                status=r.status,
                time_used_ms=r.time_used_ms,
                memory_used_kb=r.memory_used_kb,
                score=r.score,
                output=None,
                message=r.message,
            )
            for r in results
        ]
        detail.cases = cases
        return detail

    async def _judged_case_position(self, submission: Submission) -> dict[uuid.UUID, int]:
        """测试点 id → 判定集内位置。验题提交暂存集优先、生效集兜底
        （暂存晋升后 pending 清空，判题时的暂存点即现生效点）。

        只取两个集合列，避免详情请求加载整行题面（description / samples 等）。
        """
        row = (
            await self.db.execute(
                select(Problem.active_case_ids, Problem.pending_case_ids).where(
                    Problem.id == submission.problem_id
                )
            )
        ).first()
        if row is None:
            return {}
        problem = SimpleNamespace(
            active_case_ids=row.active_case_ids,
            pending_case_ids=row.pending_case_ids,
        )

        if submission.submit_type == SubmitType.VERIFY:
            ids = judged_case_ids(problem, verify=True)
            known = set(ids)
            ids += [cid for cid in judged_case_ids(problem, verify=False) if cid not in known]
        else:
            ids = judged_case_ids(problem, verify=False)
        return {cid: idx for idx, cid in enumerate(ids)}

    async def create_verify_submission(self, user: object, problem_id: uuid.UUID, body: object) -> Submission:
        # 邀请链接是 bearer 凭证（不绑定具体验题人）；无链接时仅题目管理角色可自行验题
        await self._require_verification().authorize_verify_submission(
            user, problem_id, getattr(body, "invite_token", None)
        )
        await self._validate_language(getattr(body, "language", "") or "")
        verification = await get_pending_verification(self.db, problem_id)
        if verification is None:
            raise APIError(RESOURCE_NOT_FOUND, "无进行中的验题记录", 404)
        problem = await get_problem(self.db, problem_id)
        scope = problem.pending_languages or problem.allowed_languages
        _check_language(scope, body.language)
        languages = language_choices(scope)
        if len(languages) > 1 or "sqlite" not in languages:
            if any(c.expected_output_oss_id is None for c in await list_judged_cases(self.db, problem, verify=True)):
                raise APIError(PARAM_FORMAT_INVALID, "缺少 .out 时可选语言须仅包含 SQLite", 400)
        if body.language == "sqlite":
            if judged_spj_key(problem, verify=True):
                raise APIError(PARAM_FORMAT_INVALID, "SQLite 题不支持特判程序", 400)
        elif "sqlite" in languages:
            raise APIError(PARAM_FORMAT_INVALID, "本题须使用 SQLite 提交以比较最终库", 400)
        slot = await self._acquire_slot(user, problem_id)
        try:
            return await attach_verification_code(
                self.db,
                verification.id,
                user.id,
                body.code,
                body.language,
                problem_title_snapshot=problem.title,
                sqlite_revision=problem.cases_revision if body.language == "sqlite" else None,
            )
        except Exception:
            await self._release_slot(slot)
            raise
