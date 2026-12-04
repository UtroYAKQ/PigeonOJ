"""团队题单用例：列表、创建、详情、提交、编排、下线。"""
from __future__ import annotations

import uuid

from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    PARAM_FORMAT_INVALID,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
)
from app.enums import ProblemSetStatus, ProblemSetVisibility, ProblemStatus
from app.models.problem_set import ProblemSet, ProblemSetItem
from app.models.user import User
from app.repositories.problem_set import to_summary as set_to_summary
from app.schemas.judge import SubmissionCreate, SubmissionCreatedResponse
from app.schemas.problem import ProblemDetail, TeamProblemSummary
from app.schemas.problem_set import ProblemSetSummary
from app.schemas.team import TeamProblemSetCreate
from app.access import GATE_ORG, GATE_VISIBILITY
from app.services.problem import to_problem_detail
from app.services.team.scope import TeamScopedCases
from app.utils.datetime import utcnow as _now


class TeamProblemSetCases(TeamScopedCases):
    def __init__(self, db, *, teams, problems, problem_sets, submissions, problem_repo, set_repo, team_roles, self_test=None, dispatcher=None) -> None:
        super().__init__(db, team_roles=team_roles, self_test=self_test, dispatcher=dispatcher)
        self.teams = teams
        self.problems = problems
        self.problem_sets = problem_sets
        self.submissions = submissions
        self.problem_repo = problem_repo
        self.set_repo = set_repo

    async def run_set_problem_code(
        self, user: User, team_id: uuid.UUID, set_id: uuid.UUID,
        problem_id: uuid.UUID, body: object,
    ) -> object:
        """团队题单内自测：团队门控 + 题单归属校验后复用判题自测链路。"""
        await self.require_member(user, team_id)
        await self.get_set_problem_detail(user, team_id, set_id, problem_id)
        service = self._require_self_test()
        order = await service.create_order(user, problem_id, body, gates=frozenset({GATE_VISIBILITY, GATE_ORG}))
        return await service.run_once(order, user.id)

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

    async def admin_list_problem_sets(
        self,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[ProblemSetSummary], int]:
        """团队题单管理视图（admin 全量，含已下线；免成员门）。"""
        rows, total = await self.set_repo.list_team(
            team_id,
            keyword=keyword,
            status=status,
            page=page,
            page_size=page_size,
            admin_view=True,
        )
        counts = await self.set_repo.count_items([row.id for row in rows])
        return [set_to_summary(row, counts.get(row.id, 0)) for row in rows], total

    async def count_by_teams(self, team_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """批量统计各团队题单数（管理后台团队列表装配用）。"""
        return await self.set_repo.count_by_teams(team_ids)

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
        detail = await self.problems.get_detail(
            problem_id, user, gates=frozenset({GATE_VISIBILITY, GATE_ORG})
        )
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
            gates=frozenset({GATE_VISIBILITY, GATE_ORG}),  # 团队门控（成员 + 归属）已通过，豁免题库可见性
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
        team = await self.teams.get_team_or_404(team_id)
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