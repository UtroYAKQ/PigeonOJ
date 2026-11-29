"""团队空间服务：团队题库 / 团队题单 / 团队比赛（docs/contracts.md §6.4）。

限界上下文：团队空间对题目 / 题单 / 比赛的创建与编排经本模块独立端点完成
（/teams/{team_id}/...），与公开上下文（题库中心 / 题单中心 / 比赛中心）互相隔离；
跨上下文协作经显式端口（ProblemService / ContestService / SubmissionService
装配进本服务），不直读对方聚合。

可见性模型：
- 团队题目：题库裸路径（GET /problems/{id} 等）严格按可见性门控，成员只能经
  团队上下文端点（详情 / 交题 / 自测）访问——上下文隔离；
- 团队题单 / 团队比赛：详情浏览复用题单 / 比赛模块统一端点（对团队成员放行，
  对非成员 2003），创建与编排收敛在团队空间端点。

引用语义（referenced_at 非空标记引用来源）：
- 团队题目：薄引用（壳行）——引用来源 = 本团队归属组织的组织题库 ∪ 全站公开已发布题
  （docs/contracts.md §6.4），且引用人必须是该组织成员（非组织成员的团队管理者不可见、不可引用组织题）；
  题面 / 样例 / 测试点 / 时限 / 难度 / 官方题解实时取源题，壳行只保留团队归属、可见性与发布事实；
  统计按壳行 id 独立累计；单向、不设移出 / 升级公开通道；源题归档后仍可读取作答；
- 团队题单：团队空间直接创建，恒 team_visible（无可见性入参、无复制来源）；
- 团队比赛：团队空间直接创建（contest_type='team'），无引用语义。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependency import is_admin
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    PARAM_FORMAT_INVALID,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    ContestType,
    ProblemSetStatus,
    ProblemSetVisibility,
    ProblemStatus,
    ProblemVisibility,

    RoleLevel,
    SubmissionStatus,
)
from app.models.problem import Problem
from app.models.problem_set import ProblemSet, ProblemSetItem
from app.models.team import Team
from app.models.user import User
from app.repositories.problem import ProblemRepository

from app.repositories.problem_set import ProblemSetRepository, to_summary as set_to_summary
from app.models.contest import Contest
from app.schemas.contest import (
    AnnouncementUpdate,
    BoardOut,
    ContestDelayStart,
    ContestDetail,
    ContestExtend,
    ContestSubmissionItem,
    ContestSummary,
    ContestUpdate,
    FreezeTimeUpdate,
    ScoreboardShowOut,
)
from app.schemas.judge import SubmissionCreate, SubmissionCreatedResponse
from app.schemas.problem import ProblemDetail, ProblemUpdate, TagPublic, TeamProblemSummary
from app.schemas.problem_set import ProblemSetSummary
from app.schemas.team import (
    TeamContestCreate,
    TeamProblemReferenceBatch,
    TeamProblemReferenceBatchResult,
    TeamProblemReferenceCreate,
    TeamProblemReferenceFailure,
    TeamProblemSetCreate,
)
from app.services.contest import ContestService
from app.services.judge import SubmissionService
from app.services.ports import SelfTestPort, SubmissionDispatcher
from app.services.problem import ProblemService, can_manage_problem, to_problem_detail
from app.services.problem_set import ProblemSetService
from app.services.team import TeamService


def _now() -> datetime:
    return datetime.now(timezone.utc)


class TeamSpaceService:
    """团队空间门面（Facade）：团队上下文内题目 / 题单 / 比赛的统一入口。"""

    def __init__(
        self,
        db: AsyncSession,
        teams: TeamService,
        problems: ProblemService,
        contests: ContestService,
        submissions: SubmissionService,
        problem_sets: ProblemSetService,
        *,
        self_test: SelfTestPort | None = None,
        dispatcher: SubmissionDispatcher | None = None,
    ) -> None:
        self.db = db
        self.teams = teams
        self.problems = problems
        self.contests = contests
        self.submissions = submissions
        self.problem_sets = problem_sets
        self._self_test = self_test
        self._dispatcher = dispatcher
        self.problem_repo = ProblemRepository(db)
        self.set_repo = ProblemSetRepository(db)

    def _require_self_test(self) -> SelfTestPort:
        if self._self_test is None:
            raise RuntimeError("TeamSpaceService 未装配 SelfTestPort（请经 deps Provider 构造）")
        return self._self_test

    def _require_dispatcher(self) -> SubmissionDispatcher:
        if self._dispatcher is None:
            raise RuntimeError("TeamSpaceService 未装配 SubmissionDispatcher（请经 deps Provider 构造）")
        return self._dispatcher

    # ---------------- 团队角色辅助 ----------------

    async def require_member(self, user: User, team_id: uuid.UUID) -> None:
        """团队上下文访问门：非团队成员一律 2003（团队资源不对公开上下文泄漏）。"""
        await self.teams._require_team_roles(user, team_id, level=RoleLevel.MEMBER)

    async def require_manager(self, user: User, team_id: uuid.UUID) -> None:
        """团队空间管理动作门（引用 / 建题单 / 建比赛 / 编排）：team_creator / team_admin。"""
        await self.teams._require_team_roles(user, team_id, level=RoleLevel.ADMIN)

    async def _is_team_manager(self, user: User, team_id: uuid.UUID) -> bool:
        return await self.teams.has_team_roles(user, team_id, level=RoleLevel.ADMIN)

    async def _overlay_reference_content(
        self, rows: list[Problem], items: list[TeamProblemSummary]
    ) -> None:
        """薄引用题：标题 / 难度 / 标签实时取源题；计数与作答状态仍按壳行 id 统计。"""
        pairs = [(row, item) for row, item in zip(rows, items) if row.source_problem_id is not None]
        if not pairs:
            return
        source_ids = [row.source_problem_id for row, _ in pairs]
        sources = {source.id: source for source in await self.problem_repo.get_by_ids(source_ids)}
        tags_map = await self.problems.verifications.tags_for_problems(source_ids)
        for row, item in pairs:
            source = sources.get(row.source_problem_id)
            if source is None:
                continue
            item.title = source.title
            item.difficulty = source.difficulty
            item.time_limit_ms = source.time_limit_ms
            item.memory_limit_mb = source.memory_limit_mb
            item.tags = [TagPublic.model_validate(tag) for tag in tags_map.get(source.id, [])]

    # ---------------- 团队题库 ----------------

    async def list_problems(
        self,
        user: User,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        visibility: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[TeamProblemSummary], int]:
        """团队题库列表：成员仅见 published + team_visible；团队管理仅见已发布
        （草稿 / 归档在团队空间不返回，残留草稿不作草稿箱暴露），
        并回填 needs_reverification 供发布与验题状态展示。"""
        await self.require_member(user, team_id)
        is_manager = await self._is_team_manager(user, team_id)
        rows, total = await self.problem_repo.list_team_problems(
            team_id,
            is_team_manager=is_manager,
            keyword=keyword,
            status=status,
            visibility=visibility,
            page=page,
            page_size=page_size,
        )
        items = [TeamProblemSummary.model_validate(row) for row in rows]
        if is_manager:
            flags = await self.problems.verification_flags([row.id for row in rows])
            for item in items:
                item.needs_reverification = flags.get(item.id, False)
        await self.problems.attach_counters(items)
        await self.problems.attach_tags(items)
        await self._overlay_reference_content(rows, items)
        await self.problems.attach_solve_status(items, user)
        return items, total

    async def reference_problem(
        self, user: User, team_id: uuid.UUID, body: TeamProblemReferenceCreate
    ) -> TeamProblemSummary:
        """引用题目进入团队题库（team_creator / team_admin）。

        引用 = 薄引用壳行（docs/contracts.md §6.4）：
        - 来源池 = 本组织组织题库（org_id = 团队归属组织）∪ 全站公开题，已发布；
          不再要求本人创建（组织题库为组织所有，成员全员可引用）
        - 壳行只落团队归属 / 可见性 / 引用时间 / 发布事实；题面镜像仅作 NOT NULL 占位，
          读取、判题与自测一律实时回源（题面 / 样例 / 测试点 / 时限 / 难度 / 官方题解）
        - 不复制测试点对象与标签关联，源题归档后团队题仍可读取作答
        - 统计数据（problem_counters / submissions）按壳行 id 独立累计 → 团队通过率为纯团队口径
        """
        await self.require_manager(user, team_id)
        team = await self.teams._team_or_404(team_id)
        return await self._reference_source(user, team, body.problem_id, body.visibility)

    async def reference_problems(
        self, user: User, team_id: uuid.UUID, body: TeamProblemReferenceBatch
    ) -> TeamProblemReferenceBatchResult:
        """批量引用（一次 ≤50 题）：逐题校验，部分成功照常落库。

        失败项（不存在 / 来源池外 / 已引用 / 并发重复）不影响其余题；批内重复 id 去重。
        """
        await self.require_manager(user, team_id)
        team = await self.teams._team_or_404(team_id)
        referenced: list[TeamProblemSummary] = []
        failed: list[TeamProblemReferenceFailure] = []
        for source_id in dict.fromkeys(body.problem_ids):
            try:
                referenced.append(
                    await self._reference_source(user, team, source_id, body.visibility)
                )
            except APIError as exc:
                failed.append(
                    TeamProblemReferenceFailure(
                        problem_id=source_id, code=exc.code, message=exc.message
                    )
                )
        return TeamProblemReferenceBatchResult(referenced=referenced, failed=failed)

    async def _reference_source(
        self,
        user: User,
        team: Team,
        source_problem_id: uuid.UUID,
        visibility: ProblemVisibility,
    ) -> TeamProblemSummary:
        """单题引用核心（单题 / 批量共用）：来源池校验 + 建薄引用壳行。"""
        source = await self.problem_repo.get_by_id(source_problem_id)
        if source is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        if source.team_id is not None:
            raise APIError(PARAM_FORMAT_INVALID, "团队题目不可被引用", 400)
        if source.status != ProblemStatus.PUBLISHED:
            raise APIError(RESOURCE_STATE_CONFLICT, "仅可引用已发布题目", 409)
        if source.org_id is not None:
            # 组织题对外封闭：仅可引用团队归属组织的题库题目（跨组织不互通），
            # 且引用人必须同时是该组织成员（站点 admin 例外）；团队管理者非组织成员不可引用。
            if team.org_id is None or source.org_id != team.org_id:
                raise APIError(AUTH_FORBIDDEN, "仅可引用本组织题库或全站公开题目", 403)
            if not await can_manage_problem(self.db, user, source):
                raise APIError(AUTH_FORBIDDEN, "仅组织成员可引用组织题库题目", 403)
        elif source.visibility != ProblemVisibility.PUBLIC:
            raise APIError(AUTH_FORBIDDEN, "仅可引用本组织题库或全站公开题目", 403)
        # 同团队同源题仅一份壳行（防重，uq_problems_team_source 兜底）
        if await self.problem_repo.get_team_source(team.id, source.id):
            raise APIError(RESOURCE_DUPLICATE, "该题目已引用进团队", 409)

        problem = Problem(
            title=source.title,
            background=source.background,
            description=source.description,
            input_description=source.input_description,
            output_description=source.output_description,
            note=source.note,
            solution=source.solution,
            samples=source.samples,
            samples_updated_at=source.samples_updated_at,
            # 壳行题面字段仅作 NOT NULL 占位；读取与判题一律回源，不复制测试点对象
            active_case_ids=source.active_case_ids,
            pending_case_ids=None,
            case_status=source.case_status,
            cases_revision=source.cases_revision,
            pending_verified=False,
            time_limit_ms=source.time_limit_ms,
            memory_limit_mb=source.memory_limit_mb,
            difficulty=source.difficulty,
            visibility=visibility,
            team_id=team.id,
            status=source.status,
            # 验题发布事实继承：壳行只读且内容回源，团队题无需重新验题
            verified_by=source.verified_by,
            verified_at=source.verified_at,
            published_at=source.published_at,
            referenced_at=_now(),
            source_problem_id=source.id,
            owner_id=user.id,
        )
        problem = await self.problem_repo.create(problem)
        item = TeamProblemSummary.model_validate(problem)
        await self.problems.attach_counters([item])
        await self.problems.attach_tags([item])
        await self._overlay_reference_content([problem], [item])
        return item

    async def _team_problem_or_404(
        self, team_id: uuid.UUID, problem_id: uuid.UUID
    ) -> Problem:
        problem = await self.problem_repo.get_by_id(problem_id)
        if problem is None or problem.team_id != team_id:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该团队题库中", 404)
        return problem

    async def get_problem_detail(
        self, user: User, team_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemDetail:
        """团队题库内题目详情（统一入口）：团队可见 + 题目属于该团队校验后
        复用题库详情装配；团队题目在题库裸路径不可见（上下文隔离）。"""
        await self.require_member(user, team_id)
        problem = await self._team_problem_or_404(team_id, problem_id)
        if problem.status != ProblemStatus.PUBLISHED:
            # 草稿 / 归档仅题目创建者（或 admin）可经团队空间查看
            if not (await is_admin(self.db, user) or problem.owner_id == user.id):
                raise APIError(AUTH_FORBIDDEN, "题目未发布", 403)
        elif (
            problem.visibility == ProblemVisibility.ADMIN_VISIBLE
            and not await self._is_team_manager(user, team_id)
        ):
            raise APIError(AUTH_FORBIDDEN, "无权限查看该题目", 403)
        return to_problem_detail(
            await self.problems.get_detail(problem_id, user, bypass_visibility=True)
        )

    async def create_problem_submission(
        self,
        user: User,
        team_id: uuid.UUID,
        problem_id: uuid.UUID,
        *,
        language: str,
        code: str,
    ) -> SubmissionCreatedResponse:
        """团队题库内交题（统一入口）：可见性校验 → 创建提交 → commit → 派发。"""
        await self.require_member(user, team_id)
        problem = await self._team_problem_or_404(team_id, problem_id)
        if problem.status != ProblemStatus.PUBLISHED:
            raise APIError(AUTH_FORBIDDEN, "题目未发布，不可提交", 403)
        if (
            problem.visibility == ProblemVisibility.ADMIN_VISIBLE
            and not await self._is_team_manager(user, team_id)
        ):
            raise APIError(AUTH_FORBIDDEN, "无权限提交该题目", 403)
        submission = await self.submissions.create(
            user,
            SubmissionCreate(problem_id=problem_id, language=language, code=code),
            bypass_visibility=True,  # 团队题目豁免题库可见性：团队门控（成员 + 归属）已通过
        )
        await self._require_dispatcher().dispatch(submission)
        return SubmissionCreatedResponse(
            submission_id=str(submission.id), status=submission.status
        )

    async def run_problem_code(
        self, user: User, team_id: uuid.UUID, problem_id: uuid.UUID, body: object
    ) -> object:
        """团队题库内自测（统一入口）：团队门控 + 题目归属校验后复用判题自测链路。"""
        await self.require_member(user, team_id)
        await self.get_problem_detail(user, team_id, problem_id)
        service = self._require_self_test()
        order = await service.create_order(user, problem_id, body, bypass_visibility=True)
        return await service.run_once(order, user.id)

    async def run_set_problem_code(
        self,
        user: User,
        team_id: uuid.UUID,
        set_id: uuid.UUID,
        problem_id: uuid.UUID,
        body: object,
    ) -> object:
        """团队题单内自测（统一入口）：团队门控 + 题单归属校验后复用判题自测链路。"""
        await self.require_member(user, team_id)
        await self.get_set_problem_detail(user, team_id, set_id, problem_id)
        service = self._require_self_test()
        order = await service.create_order(user, problem_id, body, bypass_visibility=True)
        return await service.run_once(order, user.id)

    async def update_team_problem_statement(
        self,
        user: User,
        team_id: uuid.UUID,
        problem_id: uuid.UUID,
        body: ProblemUpdate,
    ) -> TeamProblemSummary:
        """团队题只读：旧题面编辑入口保留兼容，写入由题库管理门统一返回 2003。"""
        await self.require_member(user, team_id)
        problem = await self._team_problem_or_404(team_id, problem_id)
        # 可见性切换收敛到独立编辑动线（ProblemStatementView 下拉），题面更新不携带
        updated = await self.problems.update(user, problem.id, body)
        item = TeamProblemSummary.model_validate(updated)
        await self.problems.attach_counters([item])
        await self.problems.attach_tags([item])
        return item

    # ---------------- 团队题单 ----------------

    async def list_problem_sets(
        self,
        user: User,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[ProblemSetSummary], int]:
        """团队题单列表：成员可见全部 team_visible 题单（团队题单恒 team_visible）；
        默认仅未下线；status 显式传入时按值过滤（团队管理视图）。"""
        await self.require_member(user, team_id)
        rows, total = await self.set_repo.list_team(
            team_id,
            keyword=keyword,
            status=status,
            page=page,
            page_size=page_size,
        )
        counts = await self.set_repo.count_items([row.id for row in rows])
        return [set_to_summary(row, counts.get(row.id, 0)) for row in rows], total

    async def create_problem_set(
        self, user: User, team_id: uuid.UUID, body: TeamProblemSetCreate
    ) -> ProblemSetSummary:
        """创建团队题单（team_creator / team_admin）：团队题单恒 team_visible
        （全队成员可见），仅团队空间内可见。

        原复制本人全站题单机制随个人出题取消一并移除（组织化改造：全站题单仅 admin 可建）。
        """
        await self.require_manager(user, team_id)
        problem_set = await self.set_repo.create(
            ProblemSet(
                title=body.title.strip(),
                description=body.description,
                owner_id=user.id,
                team_id=team_id,
                visibility=ProblemSetVisibility.TEAM_VISIBLE,
                status=ProblemSetStatus.ACTIVE,
            )
        )
        return set_to_summary(problem_set, 0)

    async def _team_set_or_404(self, team_id: uuid.UUID, set_id: uuid.UUID) -> ProblemSet:
        problem_set = await self.set_repo.get_by_id(set_id)
        if problem_set is None or problem_set.team_id != team_id:
            raise APIError(RESOURCE_NOT_FOUND, "题单不在该团队中", 404)
        return problem_set

    async def get_set_detail(self, user: User, team_id: uuid.UUID, set_id: uuid.UUID) -> object:
        """团队题单详情（团队上下文统一入口）：成员门 + 归属校验后
        复用题单详情装配（条目按 sort_order、作答状态、owner_name）；
        不再走 /problem-sets/{id} 统一端点。"""
        await self.require_member(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        return await self.problem_sets.get_detail_for_team(problem_set, user)

    async def get_set_problem_detail(
        self, user: User, team_id: uuid.UUID, set_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemDetail:
        """团队题单内题目详情（团队上下文统一入口）：成员门 + 归属校验
        （题目属于该题单）后复用题库详情装配（私有题豁免同题单统一端点口径）。"""
        await self.require_member(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        if await self.set_repo.get_item(problem_set.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该题单中", 404)
        detail = await self.problems.get_detail(problem_id, user, bypass_visibility=True)
        return to_problem_detail(detail)

    async def create_set_submission(
        self,
        user: User,
        team_id: uuid.UUID,
        set_id: uuid.UUID,
        problem_id: uuid.UUID,
        *,
        language: str,
        code: str,
    ) -> SubmissionCreatedResponse:
        """团队题单内交题（团队上下文统一入口）：成员门 + 归属校验 → 创建提交 → commit → 派发。"""
        await self.require_member(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        if await self.set_repo.get_item(problem_set.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该题单中", 404)
        problem = await self.problem_repo.get_by_id(problem_id)
        if problem is None or problem.status != ProblemStatus.PUBLISHED:
            raise APIError(AUTH_FORBIDDEN, "题目未发布，不可提交", 403)
        submission = await self.submissions.create(
            user,
            SubmissionCreate(problem_id=problem_id, language=language, code=code),
            bypass_visibility=True,  # 团队门控（成员 + 归属）已通过，豁免题库可见性
        )
        await self._require_dispatcher().dispatch(submission)
        return SubmissionCreatedResponse(
            submission_id=str(submission.id), status=submission.status
        )

    async def list_arrangeable_problems(
        self,
        user: User,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[TeamProblemSummary], int]:
        """团队编排候选搜索（团队题单编排挑题用）：已发布且
        （本团队题目 ∪ 全站公开），标题模糊；仅团队管理可调。"""
        await self.require_manager(user, team_id)
        rows, total = await self.problem_repo.list_team_arrangeable_search(
            team_id, user.id, keyword=keyword, page=page, page_size=page_size
        )
        items = [TeamProblemSummary.model_validate(row) for row in rows]
        await self._overlay_reference_content(rows, items)
        return items, total

    async def list_referenceable_problems(
        self,
        user: User,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[TeamProblemSummary], int]:
        """团队题目引用候选搜索（引用页列表用）：已发布 + 非团队题 +
        （本组织组织题 ∪ 全站公开）+ 未被该团队引用过（同团队同源仅一份快照）；
        仅团队管理可调；组织题候选只对同时具备该组织成员资格的管理者返回
        （团队管理者非组织成员不可见、不可引用，orgs.md）。"""
        await self.require_manager(user, team_id)
        team = await self.teams._team_or_404(team_id)
        include_org = False
        if team.org_id is not None:
            include_org = await self.problems.can_manage_org(user, team.org_id)
        rows, total = await self.problem_repo.list_referenceable(
            team_id, team.org_id, include_org=include_org,
            keyword=keyword, page=page, page_size=page_size
        )
        items = [TeamProblemSummary.model_validate(row) for row in rows]
        await self.problems.attach_counters(items)
        await self.problems.attach_tags(items)
        return items, total

    async def replace_set_items(
        self, user: User, team_id: uuid.UUID, set_id: uuid.UUID, items: list
    ) -> None:
        """编排团队题单题目（team_creator / team_admin）：候选 = 已发布且
        （本团队题目 ∪ 全站公开）；同一题单内不得重复。"""
        await self.require_manager(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        seen: set[uuid.UUID] = set()
        for item in items:
            if item.problem_id in seen:
                raise APIError(RESOURCE_DUPLICATE, "题目在题单中重复", 409)
            seen.add(item.problem_id)
        found = {
            problem.id: problem
            for problem in await self.problem_repo.list_team_arrangeable(
                team_id, user.id, list(seen)
            )
        }
        missing = seen - set(found)
        if missing:
            raise APIError(PARAM_FORMAT_INVALID, "题目未发布或不可见，不可加入题单", 400)
        rows = [
            ProblemSetItem(
                problem_set_id=problem_set.id,
                problem_id=item.problem_id,
                sort_order=item.sort_order,
                added_by=user.id,
            )
            for item in items
        ]
        await self.set_repo.replace_items(problem_set.id, rows, user.id)

    async def archive_problem_set(
        self, user: User, team_id: uuid.UUID, set_id: uuid.UUID
    ) -> ProblemSetSummary:
        """下线团队题单（team_creator / team_admin；不做物理删除）。"""
        await self.require_manager(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        problem_set.status = ProblemSetStatus.ARCHIVED
        problem_set.updated_at = _now()
        await self.db.flush()
        counts = await self.set_repo.count_items([problem_set.id])
        return set_to_summary(problem_set, counts.get(problem_set.id, 0))

    # ---------------- 团队比赛 ----------------

    async def list_contests(
        self,
        user: User,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[ContestSummary], int]:
        """团队比赛列表：本团队全部状态比赛（成员可见；报名 / 看题窗口随比赛端点校验）。"""
        await self.require_member(user, team_id)
        return await self.contests.list_team_contests(
            team_id, page=page, page_size=page_size, status=status, keyword=keyword
        )

    async def create_contest(
        self, user: User, team_id: uuid.UUID, body: TeamContestCreate
    ) -> ContestSummary:
        """创建团队比赛（team_creator / team_admin；contest_type='team'）。

        编排候选在公开比赛规则（已发布公开 / 本人私有）之上放开本团队题目；
        详情 / 报名 / 看题 / 交题走团队上下文端点（归属校验后复用比赛装配）。
        """
        await self.require_manager(user, team_id)
        return await self.contests.create_team_contest(user, team_id, body)

    async def _team_contest_or_404(self, team_id: uuid.UUID, contest_id: uuid.UUID) -> Contest:
        contest = await self.contests.repo.get_by_id(contest_id)
        if contest is None or contest.team_id != team_id:
            raise APIError(RESOURCE_NOT_FOUND, "比赛不在该团队中", 404)
        return contest

    async def require_team_contest(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, *, manager: bool = False
    ) -> Contest:
        """团队比赛上下文门：成员（或管理员）+ 归属校验。"""
        if manager:
            await self.require_manager(user, team_id)
        else:
            await self.require_member(user, team_id)
        return await self._team_contest_or_404(team_id, contest_id)

    async def get_contest_detail(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID
    ) -> ContestDetail:
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.get_detail(contest_id, user)

    async def register_contest(self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID) -> None:
        await self.require_team_contest(user, team_id, contest_id)
        await self.contests.register(user, contest_id)

    async def list_contest_problems(self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID):
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.list_problems(user, contest_id)

    async def search_contest_problems(
        self,
        user: User,
        team_id: uuid.UUID,
        contest_id: uuid.UUID,
        *,
        keyword: str | None,
        page: int,
        page_size: int,
    ):
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.search_arrangeable_problems(
            user, contest_id=contest_id, keyword=keyword, page=page, page_size=page_size
        )

    async def get_contest_problem_detail(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemDetail:
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.get_problem_detail(user, contest_id, problem_id)

    async def submit_contest_problem(
        self,
        user: User,
        team_id: uuid.UUID,
        contest_id: uuid.UUID,
        problem_id: uuid.UUID,
        *,
        language: str,
        code: str,
    ):
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.submit_problem(
            user, contest_id, problem_id, language=language, code=code
        )

    async def get_contest_board(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, *, reveal: bool = False
    ) -> BoardOut:
        await self.require_team_contest(user, team_id, contest_id, manager=reveal)
        return await self.contests.board(contest_id, user, reveal=reveal)

    async def list_contest_cell_accepted(
        self,
        user: User,
        team_id: uuid.UUID,
        contest_id: uuid.UUID,
        cell_user_id: uuid.UUID,
        problem_id: uuid.UUID,
    ) -> list[ContestSubmissionItem]:
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.cell_submissions(user, contest_id, cell_user_id, problem_id)

    async def list_contest_submissions(
        self,
        user: User,
        team_id: uuid.UUID,
        contest_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        keyword: str | None,
        language: str | None,
        status: SubmissionStatus | None,
        problem_id: uuid.UUID | None,
    ):
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.list_submissions(
            user, contest_id, page=page, page_size=page_size,
            keyword=keyword, language=language, status=status, problem_id=problem_id,
        )

    async def get_contest_submission(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, submission_id: uuid.UUID
    ):
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.get_submission_detail(user, contest_id, submission_id)

    async def update_contest(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, body: ContestUpdate
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.update(contest_id, user, body)

    async def unfreeze_contest(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.unfreeze(user, contest_id)

    async def update_contest_announcement(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, body: AnnouncementUpdate
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.update_announcement(user, contest_id, body)

    async def delay_contest_start(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, body: ContestDelayStart
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.delay_start(user, contest_id, body)

    async def extend_contest(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, body: ContestExtend
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.extend(user, contest_id, body)

    async def update_contest_freeze_time(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, body: FreezeTimeUpdate
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.update_freeze_time(user, contest_id, body)

    async def get_contest_scoreboard_show(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID
    ) -> ScoreboardShowOut:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.scoreboard_show(user, contest_id)

    # ---------------- 管理端只读视图（admin，免团队成员校验；docs/contracts.md §6.5） ----------------

    async def count_team_resources(
        self, team_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, dict[str, int]]:
        """批量统计各团队空间资源数（管理端列表 / 详情展示用）：
        题库 / 题单 / 比赛均为全部状态（与详情 tab 分页 total 口径一致）。"""
        from sqlalchemy import func, select

        if not team_ids:
            return {}
        result: dict[uuid.UUID, dict[str, int]] = {
            team_id: {"problems": 0, "sets": 0, "contests": 0} for team_id in team_ids
        }
        problem_rows = (
            await self.db.execute(
                select(Problem.team_id, func.count())
                .where(Problem.team_id.in_(team_ids))
                .group_by(Problem.team_id)
            )
        ).all()
        for team_id, count in problem_rows:
            result[team_id]["problems"] = int(count)
        set_rows = (
            await self.db.execute(
                select(ProblemSet.team_id, func.count())
                .where(ProblemSet.team_id.in_(team_ids))
                .group_by(ProblemSet.team_id)
            )
        ).all()
        for team_id, count in set_rows:
            result[team_id]["sets"] = int(count)
        contest_rows = (
            await self.db.execute(
                select(Contest.team_id, func.count())
                .where(
                    Contest.team_id.in_(team_ids),
                    Contest.contest_type == ContestType.TEAM,
                )
                .group_by(Contest.team_id)
            )
        ).all()
        for team_id, count in contest_rows:
            result[team_id]["contests"] = int(count)
        return result

    async def admin_list_problems(
        self,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        visibility: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[TeamProblemSummary], int]:
        """团队题库列表（admin 管理视图）：全部状态 / 可见性（含草稿与归档）；
        作答状态为个人视角，管理端不装配。"""
        rows, total = await self.problem_repo.list_team_problems(
            team_id,
            is_team_manager=False,
            admin_view=True,
            keyword=keyword,
            status=status,
            visibility=visibility,
            page=page,
            page_size=page_size,
        )
        items = [TeamProblemSummary.model_validate(row) for row in rows]
        await self.problems.attach_counters(items)
        await self.problems.attach_tags(items)
        await self._overlay_reference_content(rows, items)
        return items, total

    async def admin_list_problem_sets(
        self,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[ProblemSetSummary], int]:
        """团队题单列表（admin 管理视图）：含已下线（status 显式传入时按值过滤）。"""
        rows, total = await self.set_repo.list_team(
            team_id, keyword=keyword, status=status, page=page, page_size=page_size, admin_view=True
        )
        counts = await self.set_repo.count_items([row.id for row in rows])
        return [set_to_summary(row, counts.get(row.id, 0)) for row in rows], total

    async def admin_list_contests(
        self,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[ContestSummary], int]:
        """团队比赛列表（admin 管理视图）：本团队全部状态比赛。"""
        return await self.contests.list_team_contests(
            team_id, page=page, page_size=page_size, status=status, keyword=keyword
        )
