"""团队题库用例：列表、引用、详情、提交、自测。"""
from __future__ import annotations

import uuid

from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import ProblemStatus, SubmissionContextType
from app.models.team import Team
from app.models.user import User
from app.schemas.judge import SubmissionCreate, SubmissionCreatedResponse
from app.access import (
    GATE_ORG,
    AccessRequest,
    Action,
    Environment,
    PolicySet,
    ProblemGrant,
    ProblemPolicy,
    require,
)
from app.schemas.problem import (
    ProblemDetail,
    TeamProblemSummary,
)
from app.schemas.team import (
    TeamProblemReferenceBatch,
    TeamProblemReferenceBatchResult,
    TeamProblemReferenceCreate,
    TeamProblemReferenceFailure,
)
from app.services.problem import to_problem_detail
from app.services.team.scope import TeamScopedCases


class TeamProblemCases(TeamScopedCases):
    def __init__(self, db, *, problems, teams, submissions, problem_repo, team_roles, self_test=None, dispatcher=None) -> None:
        super().__init__(db, team_roles=team_roles, self_test=self_test, dispatcher=dispatcher)
        self.problems = problems
        self.teams = teams
        self.submissions = submissions
        self.problem_repo = problem_repo

    async def count_team_refs(self, team_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        return await self.problem_repo.count_team_refs(team_ids)

    async def admin_list_problems(
        self, team_id: uuid.UUID, *, keyword: str | None, status: str | None,
        page: int, page_size: int,
    ) -> tuple[list[TeamProblemSummary], int]:
        rows, total = await self.problem_repo.list_team_problems(
            team_id, keyword=keyword, status=status,
            page=page, page_size=page_size,
        )
        items = [TeamProblemSummary.model_validate(row) for row in rows]
        await self.problems.attach_counters(items)
        await self.problems.attach_tags(items)
        return items, total

    # ---------------- 团队题库 ----------------

    async def list_problems(
        self,
        user: User,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[TeamProblemSummary], int]:
        """团队题库列表：成员见已发布（引用即授权，团队侧只读）；团队管理同视图
        （草稿 / 归档在团队空间不返回，残留草稿不作草稿箱暴露），
        并回填 needs_reverification 供发布与验题状态展示。"""
        await self.require_member(user, team_id)
        is_manager = await self.is_manager(user, team_id)
        rows, total = await self.problem_repo.list_team_problems(
            team_id,
            keyword=keyword,
            status=status,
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

        await self.problems.attach_solve_status(items, user)
        return items, total

    async def list_arrangeable_problems(
        self,
        user: User,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        page: int,
        page_size: int,
        org_only: bool = False,
    ) -> tuple[list[TeamProblemSummary], int]:
        """团队编排候选搜索：已发布且（全站公开 ∪ 有权使用的所属组织题目 ∪ 合法历史团队引用），标题模糊；仅团队管理可调。"""
        await self.require_manager(user, team_id)
        rows, total = await self.problem_repo.list_team_arrangeable_search(
            team_id, viewer_id=user.id, keyword=keyword, page=page, page_size=page_size, org_only=org_only
        )
        return [TeamProblemSummary.model_validate(row) for row in rows], total

    async def preview_arrangeable_problem(self, user: User, team_id: uuid.UUID, problem_id: uuid.UUID,
                                         *, contest_id: uuid.UUID | None = None) -> ProblemDetail:
        await self.require_manager(user, team_id)
        rows = await self.problem_repo.list_team_arrangeable(team_id, [problem_id], viewer_id=user.id, contest_id=contest_id)
        if not rows:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        return to_problem_detail(
            await self.problems.get_detail(problem_id, user, grant=ProblemGrant(
                user.id, problem_id, Action.VIEW, ProblemPolicy.distribution(rows[0].org_id is not None), team_id,
            )), direct_editorial_only=True,
        )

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
        （本组织组织题 ∪ 全站公开）+ 未被该团队引用过；仅团队管理可调；
        组织题候选只对同时具备该组织成员资格的管理者返回。"""
        await self.require_manager(user, team_id)
        team = await self.teams.get_team_or_404(team_id)
        include_org = False
        if team.org_id is not None:
            include_org = await self.problems.can_manage_org(user, team.org_id)
        rows, total = await self.problem_repo.list_referenceable(
            team_id,
            team.org_id,
            include_org=include_org,
            keyword=keyword,
            page=page,
            page_size=page_size,
        )
        items = [TeamProblemSummary.model_validate(row) for row in rows]
        await self.problems.attach_counters(items)
        await self.problems.attach_tags(items)
        return items, total

    async def reference_problem(
        self, user: User, team_id: uuid.UUID, body: TeamProblemReferenceCreate
    ) -> TeamProblemSummary:
        """引用题目进入团队题库（team_creator / team_admin）。

        引用仅建立 team_problem_refs 关系，使用真实题 ID（docs/contracts.md §6.4）。
        """
        await self.require_manager(user, team_id)
        team = await self.teams.get_team_or_404(team_id)
        return await self._reference_source(user, team, body.problem_id)

    async def reference_problems(
        self, user: User, team_id: uuid.UUID, body: TeamProblemReferenceBatch
    ) -> TeamProblemReferenceBatchResult:
        """批量引用（一次 ≤50 题）：逐题校验，部分成功照常落库。

        失败项（不存在 / 来源池外 / 已引用 / 并发重复）不影响其余题；批内重复 id 去重。
        """
        await self.require_manager(user, team_id)
        team = await self.teams.get_team_or_404(team_id)
        referenced: list[TeamProblemSummary] = []
        failed: list[TeamProblemReferenceFailure] = []
        for source_id in dict.fromkeys(body.problem_ids):
            try:
                referenced.append(
                    await self._reference_source(user, team, source_id)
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
    ) -> TeamProblemSummary:
        """单题引用核心（单题 / 批量共用）：来源池校验 + 建团队引用关系。

        题目二元化：团队题库 = 对全站 / 组织真实题的引用（team_problem_refs），
        不再复制壳行；读取 / 判题 / 统计一律按真实题 id（docs/contracts.md §6）。
        """
        source = await self.problem_repo.get_by_id(source_problem_id)
        if source is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        actor = await self._actor_for(user)
        direct = await PolicySet(ProblemPolicy()).decide(
            AccessRequest(actor=actor, resource=source, action=Action.VIEW)
        )
        existing = await self.problem_repo.get_team_source(team.id, source.id)
        # A current reference is itself a valid way to know a published source,
        # even if the caller has no independent source-library access.
        referenced_visible = (
            existing is not None
            and source.status == ProblemStatus.PUBLISHED
            and (source.org_id is None or source.org_id == team.org_id)
        )
        if not direct.allowed and not referenced_visible:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        if source.status != ProblemStatus.PUBLISHED:
            raise APIError(RESOURCE_STATE_CONFLICT, "仅可引用已发布题目", 409)
        if existing is not None:
            raise APIError(RESOURCE_DUPLICATE, "该题目已引用进团队", 409)

        include_org = team.org_id is not None and await self.problems.can_manage_org(
            user, team.org_id
        )
        referenceable = await self.problem_repo.get_referenceable(
            team.id, team.org_id, include_org=include_org, problem_id=source.id
        )
        if referenceable is None:
            await require(
                PolicySet(ProblemPolicy()),
                AccessRequest(
                    actor=actor,
                    resource=source,
                    action=Action.REFERENCE,
                    environment=Environment(
                        gates=frozenset({GATE_ORG}) if include_org else frozenset()
                    ),
                ),
            )
            raise APIError(RESOURCE_NOT_FOUND, "题目不在可引用来源池中", 404)

        await self.problem_repo.add_team_ref(team.id, source.id, user.id)
        item = TeamProblemSummary.model_validate(source)
        await self.problems.attach_counters([item])
        await self.problems.attach_tags([item])
        return item

    async def _team_problem_or_404(
        self, team_id: uuid.UUID, problem_id: uuid.UUID
    ):
        problem = await self.problem_repo.team_problem_access(team_id, problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该团队题库中", 404)
        if not problem.referenced:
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
            raise APIError(AUTH_FORBIDDEN, "题目未发布", 403)
        return to_problem_detail(
            await self.problems.get_detail(
                problem_id, user, grant=ProblemGrant.team_reference(user, team_id, problem_id, Action.VIEW, problem)
            ),
            direct_editorial_only=True,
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
        team = await self.teams.get_team_or_404(team_id)
        problem = await self._team_problem_or_404(team_id, problem_id)
        if problem.status != ProblemStatus.PUBLISHED:
            raise APIError(AUTH_FORBIDDEN, "题目未发布，不可提交", 403)

        submission = await self.submissions.create(
            user,
            SubmissionCreate(problem_id=problem_id, language=language, code=code),
            grant=ProblemGrant.team_reference(user, team_id, problem_id, Action.SUBMIT, problem),  # 团队题目豁免题库可见性：团队门控（成员 + 归属）已通过
            context_type=SubmissionContextType.TEAM,
            context_org_id=team.org_id,
            context_team_id=team_id,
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
        problem = await self._team_problem_or_404(team_id, problem_id)
        if problem.status != ProblemStatus.PUBLISHED:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        service = self._require_self_test()
        order = await service.create_order(user, problem_id, body, grant=ProblemGrant.team_reference(user, team_id, problem_id, Action.RUN, problem))
        return await service.run_once(order, user.id)


    async def update_team_problem_statement(
        self,
        user: User,
        team_id: uuid.UUID,
        problem_id: uuid.UUID,
    ) -> TeamProblemSummary:
        """团队题只读：题目二元化后团队题库只是对真实题的引用，题面编辑走题库管理。"""
        await self.require_member(user, team_id)
        await self._team_problem_or_404(team_id, problem_id)
        raise APIError(AUTH_FORBIDDEN, "团队题目只读，请在题库管理中编辑", 403)