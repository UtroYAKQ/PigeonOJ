"""团队题单用例：列表、创建、详情、提交、编排、下线。"""
from __future__ import annotations

import uuid

from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    APIError,
    PARAM_FORMAT_INVALID,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    ProblemSetStatus,
    ProblemSetVisibility,
    ProblemStatus,
    ProblemVisibility,
    RoleLevel,
    SubmissionContextType,
    SubmissionStatus,
    SubmitType,
)
from app.models.problem_set import ProblemSet, ProblemSetItem
from app.models.user import User
from app.repositories.problem_set import to_summary as set_to_summary
from app.schemas.judge import SubmissionCreate, SubmissionCreatedResponse, SubmissionDetailOut
from app.schemas.problem import ProblemDetail, TeamProblemSummary
from app.schemas.problem_set import (
    ProblemSetItemsArrange,
    ProblemSetSummary,

    TeamSetBoardMember,
    TeamSetBoardOut,
    TeamSetBoardProblem,
    TeamSetSubmissionItem,
)
from app.schemas.team import TeamProblemSetCreate, TeamProblemSetImport
from app.access import AccessRequest, Action, PolicySet, ProblemGrant, ProblemSetPolicy, require, require_org_role
from app.services.problem import to_problem_detail
from app.services.problem_set.arrange import apply_page_arrange
from app.services.team.scope import TeamScopedCases
from app.utils.datetime import utcnow as _now


class TeamProblemSetCases(TeamScopedCases):
    def __init__(self, db, *, teams, problems, problem_sets, submissions, problem_repo, set_repo, team_roles, org_roles=None, self_test=None, dispatcher=None) -> None:
        super().__init__(
            db,
            team_roles=team_roles,
            org_roles=org_roles,
            self_test=self_test,
            dispatcher=dispatcher,
        )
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
        grant = await self._set_problem_grant(user, team_id, set_id, problem_id, Action.RUN)
        service = self._require_self_test()
        order = await service.create_order(user, problem_id, body, grant=grant)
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
        if status not in (None, ProblemSetStatus.ACTIVE) and not await self.is_manager(user, team_id):
            status = None
        rows, total = await self.set_repo.list_team(
            team_id,
            keyword=keyword,
            status=status,
            page=page,
            page_size=page_size,
        )
        counts = await self.set_repo.count_items([row.id for row in rows])
        org_names = await self.set_repo.org_names(
            [row.source_org_id for row in rows if row.source_org_id is not None]
        )
        return [
            set_to_summary(
                row,
                counts.get(row.id, 0),
                source_org_name=(
                    org_names.get(row.source_org_id) if row.source_org_id else None
                ),
            )
            for row in rows
        ], total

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
        org_names = await self.set_repo.org_names(
            [row.source_org_id for row in rows if row.source_org_id is not None]
        )
        return [
            set_to_summary(
                row,
                counts.get(row.id, 0),
                source_org_name=(
                    org_names.get(row.source_org_id) if row.source_org_id else None
                ),
            )
            for row in rows
        ], total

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

    async def import_org_set(
        self, user: User, team_id: uuid.UUID, body: TeamProblemSetImport
    ) -> ProblemSetSummary:
        """从组织预设题单一键导入团队题单：团队管理 + 来源组织管理员双门。

        目标团队必须归属来源组织（跨组织不互通）；同团队同来源只导入一次；
        快照复制（组织题先引用进团队，再生成团队题单条目），来源组织 / 来源题单可溯源。
        """
        await self.require_manager(user, team_id)
        team = await self.teams.get_team_or_404(team_id)
        if team.org_id is None:
            raise APIError(PARAM_FORMAT_INVALID, "团队未归属组织，不能导入组织题单", 400)
        if team.org_id != body.org_id:
            raise APIError(PARAM_FORMAT_INVALID, "不能跨组织导入组织题单", 400)
        await require_org_role(
            await self._actor_for(user), body.org_id, level=RoleLevel.ADMIN
        )
        source = await self.set_repo.get_by_id(body.set_id)
        if source is None or source.org_id != body.org_id:
            raise APIError(RESOURCE_NOT_FOUND, "题单不存在", 404)
        if source.status != ProblemSetStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "题单已下线，不能导入", 409)
        if await self.set_repo.get_by_source(team.id, source.id) is not None:
            raise APIError(RESOURCE_DUPLICATE, "该组织题单已导入本团队", 409)

        rows = await self.set_repo.list_items_with_problem(source.id)
        if not rows:
            raise APIError(PARAM_FORMAT_INVALID, "题单为空，不能导入", 400)
        invalid = [
            problem
            for _, problem in rows
            if problem.status != ProblemStatus.PUBLISHED
            or not (
                problem.org_id == body.org_id
                or (
                    problem.org_id is None
                    and problem.visibility == ProblemVisibility.PUBLIC
                )
            )
        ]
        if invalid:
            titles = "、".join(problem.title for problem in invalid[:3])
            suffix = f" 等 {len(invalid)} 题" if len(invalid) > 3 else ""
            raise APIError(
                PARAM_FORMAT_INVALID,
                f"题单含不可引用题目：{titles}{suffix}",
                400,
            )

        problem_ids = [problem.id for _, problem in rows]
        referenced = await self.set_repo.list_team_ref_problem_ids(team.id, problem_ids)
        new_ids = [problem_id for problem_id in problem_ids if problem_id not in referenced]
        try:
            if new_ids:
                await self.set_repo.add_team_refs(team.id, new_ids, user.id)
            problem_set = await self.set_repo.create(
                ProblemSet(
                    title=source.title,
                    description=source.description,
                    owner_id=user.id,
                    team_id=team.id,
                    source_org_id=source.org_id,
                    source_set_id=source.id,
                    visibility=ProblemSetVisibility.TEAM_VISIBLE,
                    status=ProblemSetStatus.ACTIVE,
                )
            )
            await self.set_repo.replace_items(
                problem_set.id,
                [
                    ProblemSetItem(
                        problem_set_id=problem_set.id,
                        problem_id=problem.id,
                        sort_order=item.sort_order,
                        added_by=user.id,
                    )
                    for item, problem in rows
                ],
                user.id,
            )
        except IntegrityError:
            await self.db.rollback()
            raise APIError(
                RESOURCE_DUPLICATE, "该组织题单已导入本团队", 409
            ) from None

        org_names = await self.set_repo.org_names([source.org_id])
        return set_to_summary(
            problem_set,
            len(rows),
            source_org_name=org_names.get(source.org_id),
        )

    async def _team_set_or_404(self, team_id: uuid.UUID, set_id: uuid.UUID) -> ProblemSet:
        problem_set = await self.set_repo.get_by_id(set_id)
        if problem_set is None or problem_set.team_id != team_id:
            raise APIError(RESOURCE_NOT_FOUND, "题单不在该团队中", 404)
        return problem_set

    async def _visible_team_set(self, user: User, team_id: uuid.UUID, set_id: uuid.UUID) -> ProblemSet:
        await self.require_member(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        await require(PolicySet(ProblemSetPolicy()), AccessRequest(
            actor=await self._actor_for(user), resource=problem_set, action=Action.VIEW,
        ))
        return problem_set

    async def get_set_detail(
        self,
        user: User,
        team_id: uuid.UUID,
        set_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> object:
        """团队题单详情（团队上下文统一入口）：成员门 + 归属校验后
        复用题单详情装配（条目按 sort_order 分页、作答状态、owner_name）；
        不再走 /problem-sets/{id} 统一端点。"""
        problem_set = await self._visible_team_set(user, team_id, set_id)
        return await self.problem_sets.get_detail_for_team(
            problem_set, user, page=page, page_size=page_size
        )

    async def _set_problem_grant(
        self, user: User, team_id: uuid.UUID, set_id: uuid.UUID, problem_id: uuid.UUID, action: Action
    ) -> ProblemGrant:
        problem_set = await self._visible_team_set(user, team_id, set_id)
        if await self.set_repo.get_item(problem_set.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该题单中", 404)
        return await self.distributed_problem_grant(user, team_id, problem_id, action)

    async def get_set_problem_detail(
        self, user: User, team_id: uuid.UUID, set_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemDetail:
        """团队题单内题目详情（团队上下文统一入口）：成员门 + 归属校验
        （题目属于该题单）后复用题库详情装配（私有题豁免同题单统一端点口径）。"""
        grant = await self._set_problem_grant(user, team_id, set_id, problem_id, Action.VIEW)
        detail = await self.problems.get_detail(
            problem_id, user, grant=grant
        )
        return to_problem_detail(detail, direct_editorial_only=True)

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
        grant = await self._set_problem_grant(user, team_id, set_id, problem_id, Action.SUBMIT)
        team = await self.teams.get_team_or_404(team_id)
        submission = await self.submissions.create(
            user=user,
            body=SubmissionCreate(problem_id=problem_id, language=language, code=code),
            context_type=SubmissionContextType.TEAM,
            context_org_id=team.org_id,
            context_team_id=team_id,
            grant=grant,  # 团队门控（成员 + 归属）已通过，豁免题库可见性
        )
        await self._require_dispatcher().dispatch(submission)
        return SubmissionCreatedResponse(
            submission_id=str(submission.id), status=submission.status
        )

    async def get_set_submission_detail(
        self, user: User, team_id: uuid.UUID, set_id: uuid.UUID, submission_id: uuid.UUID
    ) -> SubmissionDetailOut:
        """团队题单提交详情（团队管理者）：仅题单内题目、当前在册成员、练习提交。"""
        await self.require_manager(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        brief = await self.submissions.get_submission_brief(submission_id)
        if (
            brief is None
            or brief.context_type != SubmissionContextType.TEAM
            or brief.context_team_id != team_id
            or brief.submit_type != SubmitType.PRACTICE
            or brief.contest_id is not None
        ):
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        if await self.set_repo.get_item(problem_set.id, brief.problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        if not await self.teams.is_active_member(team_id, brief.user_id):
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        detail = await self.submissions.build_detail_by_id(submission_id)
        if detail is None:
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        return detail

    async def list_set_submissions(
        self,
        user: User,
        team_id: uuid.UUID,
        set_id: uuid.UUID,
        *,
        status: SubmissionStatus | None,
        language: str | None,
        problem_id: uuid.UUID | None,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[TeamSetSubmissionItem], int]:
        """团队题单提交记录（团队管理者）：题单题目 × 当前在册成员 × 练习提交，分页。"""
        await self.require_manager(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        await self.submissions.validate_language_filter(language)
        items = await self.set_repo.list_items_with_problem(problem_set.id)
        meta = {
            problem.id: (problem.title, index)
            for index, (_, problem) in enumerate(items, start=1)
        }
        member_ids = await self.teams.list_active_member_ids(team_id)
        problem_ids = list(meta)
        if not problem_ids or not member_ids:
            return [], 0
        rows, total = await self.submissions.list_team_set_summaries(
            team_id=team_id,
            problem_ids=problem_ids,
            user_ids=member_ids,
            status=status,
            language=language,
            problem_id=problem_id,
            keyword=keyword,
            page=page,
            page_size=page_size,
        )
        result = []
        for row in rows:
            title, order = meta.get(row.problem_id, ("", None))
            result.append(
                TeamSetSubmissionItem(
                    id=row.id,
                    user_id=row.user_id,
                    nickname=row.nickname,
                    avatar_url=row.avatar_url,
                    problem_id=row.problem_id,
                    problem_title=title,
                    problem_order=order,
                    language=row.language,
                    status=row.status,
                    score=row.score,
                    time_used_ms=row.time_used_ms,
                    memory_used_kb=row.memory_used_kb,
                    created_at=row.created_at,
                )
            )
        return result, total

    async def get_set_board(
        self,
        user: User,
        team_id: uuid.UUID,
        set_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
    ) -> TeamSetBoardOut:
        """团队题单排行榜（团队成员可见）：成员按总分排行，其后逐题展示各题最高分。

        口径与提交记录一致（练习提交、排除比赛 / 验题，只统计当前在册成员）；
        成员单题取最高分，总分 = 各题最高分之和；未提交的题分数为 None。
        只装配当前页成员，避免全量矩阵响应。
        """
        problem_set = await self._visible_team_set(user, team_id, set_id)
        items = await self.set_repo.list_items_with_problem(problem_set.id)
        problems = [
            TeamSetBoardProblem(
                problem_id=problem.id,
                title=problem.title,
                order=index,
            )
            for index, (_, problem) in enumerate(items, start=1)
        ]
        problem_ids = [problem.problem_id for problem in problems]
        members = await self.teams.list_active_member_briefs(team_id)
        scores = await self.submissions.team_member_problem_scores(
            team_id=team_id,
            problem_ids=problem_ids,
            user_ids=[member.user_id for member in members],
        )
        total_by_user: dict[uuid.UUID, int] = {}
        for (member_id, _), score in scores.items():
            total_by_user[member_id] = total_by_user.get(member_id, 0) + score
        # 按总分降序排行；同分按昵称、用户 id 稳定兜底。
        ordered = sorted(
            members,
            key=lambda member: (
                -total_by_user.get(member.user_id, 0),
                member.nickname,
                str(member.user_id),
            ),
        )
        start = (page - 1) * page_size
        page_members = ordered[start : start + page_size]
        rows = [
            TeamSetBoardMember(
                rank=start + index,
                user_id=member.user_id,
                nickname=member.nickname,
                total_score=total_by_user.get(member.user_id, 0),
                scores=[
                    scores.get((member.user_id, problem_id))
                    for problem_id in problem_ids
                ],
            )
            for index, member in enumerate(page_members, start=1)
        ]
        return TeamSetBoardOut(
            set_id=problem_set.id,
            team_id=problem_set.team_id,
            problem_count=len(problems),
            problems=problems,
            rows=rows,
            total=len(ordered),
            page=page,
            page_size=page_size,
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

    async def add_set_item(
        self, user: User, team_id: uuid.UUID, set_id: uuid.UUID, problem_id: uuid.UUID
    ) -> None:
        """增量编排团队题单：向末尾添加单题（候选见 replace_set_items）。"""
        await self.require_manager(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        if await self.set_repo.get_item(problem_set.id, problem_id) is not None:
            raise APIError(RESOURCE_DUPLICATE, "题目在题单中重复", 409)
        found = await self.problem_repo.list_team_arrangeable(
            team_id, user.id, [problem_id]
        )
        if not found:
            raise APIError(PARAM_FORMAT_INVALID, "题目未发布或不可见，不可加入题单", 400)
        max_order = await self.set_repo.get_max_sort_order(problem_set.id)
        await self.set_repo.create_item(
            ProblemSetItem(
                problem_set_id=problem_set.id,
                problem_id=problem_id,
                sort_order=(max_order + 1) if max_order is not None else 0,
                added_by=user.id,
            )
        )

    async def remove_set_item(
        self, user: User, team_id: uuid.UUID, set_id: uuid.UUID, problem_id: uuid.UUID
    ) -> None:
        """增量编排团队题单：移除单题（题目不在题单 404）。"""
        await self.require_manager(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        if await self.set_repo.get_item(problem_set.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该题单中", 404)
        await self.set_repo.delete_item(problem_set.id, problem_id)

    async def move_set_item(
        self,
        user: User,
        team_id: uuid.UUID,
        set_id: uuid.UUID,
        problem_id: uuid.UUID,
        position: int,
    ) -> None:
        """增量编排团队题单：把单题移动到全局 0-based 位置并重排。"""
        await self.require_manager(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        if await self.set_repo.get_item(problem_set.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该题单中", 404)
        ordered = await self.set_repo.list_item_problem_ids(problem_set.id)
        ordered.remove(problem_id)
        target = min(max(position, 0), len(ordered))
        ordered.insert(target, problem_id)
        await self.set_repo.set_item_orders(problem_set.id, ordered)

    async def arrange_set_page(
        self,
        user: User,
        team_id: uuid.UUID,
        set_id: uuid.UUID,
        body: ProblemSetItemsArrange,
    ) -> None:
        """增量编排团队题单：按页整页批量提交（统一保存）。

        删除 / 本页重排 / 末尾追加在单事务内落库；候选 = 本团队题目 ∪ 全站公开，
        只移动当前页内相对顺序，不触碰其他页题目。
        """
        await self.require_manager(user, team_id)
        problem_set = await self._team_set_or_404(team_id, set_id)
        if body.appended_problem_ids:
            found = await self.problem_repo.list_team_arrangeable(
                team_id, user.id, list(body.appended_problem_ids)
            )
            if len(found) != len(body.appended_problem_ids):
                raise APIError(
                    PARAM_FORMAT_INVALID, "题目未发布或不可见，不可加入题单", 400
                )
        ordered = await self.set_repo.list_item_problem_ids(problem_set.id)
        await apply_page_arrange(
            self.set_repo,
            set_id=problem_set.id,
            ordered=ordered,
            body=body,
            added_by=user.id,
        )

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
