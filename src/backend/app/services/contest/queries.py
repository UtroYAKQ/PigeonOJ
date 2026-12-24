"""比赛域查询：比赛中心、详情、赛内题目浏览。"""
from __future__ import annotations
import logging
import uuid
from datetime import datetime

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import (
    ContestType,
    RegistrationStatus,
)
from app.access import (
    AccessRequest,
    Action,
    Capability,
    PolicySet,
    ProblemGrant,
    ProblemPolicy,
    Scope,
)
from app.models.contest import Contest, ContestProblem
from app.models.judge import Submission
from app.models.problem import Problem
from app.models.user import User
from app.repositories.contest import ContestRepository
from app.schemas.contest import (
    AdminContestRegistration,
    ContestDetail,
    ContestProblemItemOut,
    ContestSubmissionItem,
    ContestSummary,
    MyContestItem,
)
from app.schemas.problem import ProblemDetail
from app.services.problem import to_problem_detail
from app.utils.datetime import utcnow as _now
from app.access import contest_phase
from app.services.contest.scoring import (
    _freeze_moment,
)

logger = logging.getLogger(__name__)



class ContestQueryCases:
    async def list_center(
        self, *, page: int, page_size: int, status: str | None, keyword: str | None = None
    ) -> tuple[list[ContestSummary], int]:
        now = _now()
        rows, total = await self.repo.list_public(
            page=page, page_size=page_size, status=status, keyword=keyword, now=now
        )
        return await self._to_summaries(self.repo, rows, now=now), total

    async def list_admin_registrations(
        self,
        contest_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[AdminContestRegistration], int]:
        """站点管理端正式比赛名单（包括团队比赛）。"""
        await self._get_contest(contest_id)
        rows, total = await self.repo.list_contest_registrations(
            contest_id, page=page, page_size=page_size, keyword=keyword,
        )
        return [AdminContestRegistration.model_validate(row) for row in rows], total

    async def get_detail(self, contest_id: uuid.UUID, viewer: User | None) -> ContestDetail:
        contest = await self._get_contest(contest_id)
        now = _now()
        registration = (
            await self.repo.get_registration(contest.id, viewer.id) if viewer else None
        )
        my_status = registration.status if registration else None
        registered = my_status == RegistrationStatus.REGISTERED
        actor = await self._actor_for(viewer)
        environment = await self._contest_environment(contest, viewer, now=now, registered=registered)
        # 不在入场授权前装配任何比赛摘要；同一请求内使用同一时间与资格快照。
        await self._contest_decision(viewer, contest, Action.VIEW, environment=environment)
        summary = await self._to_summary(self.repo, contest)
        summary.status = contest_phase(contest, now)
        scope = Scope.contest(contest.id)
        manage_decision = await self._contest_access.decide(
            AccessRequest(
                actor=actor,
                resource=contest,
                action=Action.MANAGE,
                scope=scope,
                environment=environment,
            )
        )
        can_manage = manage_decision.allowed
        submit_decision = await self._contest_access.decide(
            AccessRequest(
                actor=actor,
                resource=contest,
                action=Action.SUBMIT,
                scope=scope,
                environment=environment,
            )
        )
        problem_decision = await self._contest_access.decide(
            AccessRequest(
                actor=actor,
                resource=contest,
                action=Action.VIEW_PROBLEMS,
                scope=scope,
                environment=environment,
            )
        )
        submission_decision = await self._contest_access.decide(
            AccessRequest(actor=actor, resource=contest, action=Action.VIEW_SUBMISSIONS,
                          scope=scope, environment=environment)
        )
        can_view_problems = problem_decision.allowed
        full_access = problem_decision.can(Capability.VIEW_ALL_PROBLEMS)
        items: list[ContestProblemItemOut] = []
        if can_view_problems:
            rows = await self._visible_problem_rows(contest, full_access=full_access)
            solved_map = await self._contest_solve_map(contest.id, viewer, rows)
            stats_map = await self._problem_stats_map(
                contest, viewer, [problem.id for _, problem in rows], can_manage=can_manage
            )
            for cp, problem in rows:
                accepted_count, submission_count = stats_map.get(problem.id, (0, 0))
                items.append(
                    ContestProblemItemOut(
                        problem_id=problem.id,
                        letter=cp.letter,
                        score=cp.score,
                        sort_order=cp.sort_order,
                        title=problem.title,
                        difficulty=problem.difficulty,
                        solved=solved_map.get(problem.id),
                        accepted_count=accepted_count,
                        submission_count=submission_count,
                    )
                )
        registration_decision = await self._contest_access.decide(
            AccessRequest(actor=actor, resource=contest, action=Action.REGISTER,
                          scope=scope, environment=environment)
        )
        return ContestDetail(
            **summary.model_dump(),
            identifier_prompt=contest.identifier_prompt,
            my_participant_identifier=registration.participant_identifier if registered else None,
            my_registration=my_status,
            can_register=registration_decision.allowed,
            invite_link_active=bool(contest.invite_token_hash) if can_manage else None,
            can_view_problems=can_view_problems,
            # 交题窗口与 submit_problem 端点一致：赛中限报名者，赛后对所有登录用户开放补题
            can_test=submit_decision.can(Capability.PRE_TEST),
            can_submit=submit_decision.can(Capability.SUBMIT),
            can_manage=can_manage,
            submissions_scope=("denied" if not submission_decision.allowed
                               else "all" if submission_decision.can(Capability.VIEW_ALL_SUBMISSIONS)
                               else "own"),
            server_now=now,
            announcement=contest.announcement,
            announcement_updated_at=contest.announcement_updated_at,
            problems=items,
        )

    async def _contest_solve_map(
        self,
        contest_id: uuid.UUID,
        viewer: User | None,
        rows: list[tuple[ContestProblem, Problem]],
    ) -> dict[uuid.UUID, bool]:
        """查看者在本场比赛的逐题作答状态（匿名 / 无查看需要时为空 map）。

        口径 = 本场比赛提交（含补题）：AC 为已解出，有提交未 AC 为已尝试；
        练习 / 验题通过不计入，避免跨场景误标「已写」。
        """
        if viewer is None:
            return {}
        return await self.repo.solve_status_map_for_contest(
            contest_id, viewer.id, [problem.id for _, problem in rows]
        )

    async def _problem_stats_map(
        self,
        contest: Contest,
        viewer: User | None,
        problem_ids: list[uuid.UUID],
        *,
        can_manage: bool | None = None,
    ) -> dict[uuid.UUID, tuple[int, int]]:
        """本场逐题统计（通过人数 / 提交数）。

        封榜期对非管理角色按封榜边界截断，与榜单同口径，避免通过题目列表
        推断封榜后的赛果；管理角色看实时值（与 reveal=true 一致）。
        """
        if can_manage is None:
            can_manage = await self._can_manage(viewer, contest)
        cutoff = _freeze_moment(contest) if contest.board_frozen and not can_manage else None
        return await self.repo.problem_submission_stats(contest.id, problem_ids, cutoff=cutoff)

    async def list_problems(
        self, user: User, contest_id: uuid.UUID
    ) -> list[ContestProblemItemOut]:
        """比赛题目列表：赛中限报名者，赛后对所有登录用户开放（补题浏览）；带本场作答状态。"""
        contest = await self._get_contest(contest_id)
        problem_decision = await self._ensure_problems_visible(contest, user)

        can_manage = await self._can_manage(user, contest)
        rows = await self._visible_problem_rows(
            contest,
            full_access=problem_decision.can(Capability.VIEW_ALL_PROBLEMS),
        )
        solved_map = await self._contest_solve_map(contest.id, user, rows)
        stats_map = await self._problem_stats_map(
            contest, user, [problem.id for _, problem in rows], can_manage=can_manage
        )
        return [
            ContestProblemItemOut(
                problem_id=problem.id,
                letter=cp.letter,
                score=cp.score,
                sort_order=cp.sort_order,
                title=problem.title,
                difficulty=problem.difficulty,
                solved=solved_map.get(problem.id),
                accepted_count=stats_map.get(problem.id, (0, 0))[0],
                submission_count=stats_map.get(problem.id, (0, 0))[1],
            )
            for cp, problem in rows
        ]

    async def get_problem_detail(
        self, user: User, contest_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemDetail:
        """比赛内题目详情（统一入口）：窗口校验后复用题库详情装配。

        未报名者仅赛后可见，且限公开题（私有题编排不泄漏，按不存在处理 3001）。
        """
        contest = await self._get_contest(contest_id)
        environment = await self._contest_environment(contest, user)
        gates, _ = await self._contest_problem_access(contest, user, problem_id, environment=environment)
        detail = await self._require_problem_detail().get_detail(
            problem_id,
            user,
            grant=ProblemGrant(user.id, problem_id, Action.VIEW, gates, contest.team_id),
            environment=environment,
            access=PolicySet(ProblemPolicy(), self._contest_scope),
            scope=Scope.contest(contest.id),
        )
        return to_problem_detail(detail)

    async def list_my_contests(
        self, user: User, *, page: int, page_size: int, status: str | None,
        keyword: str | None = None,
    ) -> tuple[list[MyContestItem], int]:
        rows, total = await self.repo.list_user_registrations(
            user.id, page=page, page_size=page_size, status=status, keyword=keyword,
            site_admin=await self._is_site_admin(user),
        )
        summaries = await self._to_summaries(self.repo, [contest for _, contest in rows], now=_now())
        teams = await self.role_service.active_team_ids(user.id, {c.team_id for _, c in rows if c.team_id})
        items = [
            MyContestItem(
                locked=contest.team_id is not None and contest.team_id not in teams,
                **summary.model_dump(),
                my_registration=registration.status,
                team_id=contest.team_id,
            )
            for (registration, contest), summary in zip(rows, summaries)
        ]
        for item in items:
            if item.locked:
                item.description = None
                item.logo = None
        return items, total


    async def _visible_problem_rows(
        self, contest: Contest, *, full_access: bool
    ) -> list[tuple[ContestProblem, Problem]]:
        rows = await self.repo.list_contest_problems(contest.id, team_id=contest.team_id)
        return [(cp, p) for cp, p in rows
                if ProblemPolicy.distributed_gates(p, full_access=full_access) is not None]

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
            visibility=contest.visibility,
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
    async def _to_summaries(repo: ContestRepository, contests: list[Contest], *, now: datetime | None = None) -> list[ContestSummary]:
        """列表页批量装配：页内全部比赛共 2 条聚合查询（逐行调用 _to_summary 是 2N 条的 N+1）。"""
        ids = [c.id for c in contests]
        counts = await repo.count_registrations(ids)
        problems = await repo.count_problems(ids)
        summaries = [ContestQueryCases._build_summary(c, counts, problems) for c in contests]
        if now is not None:
            for contest, summary in zip(contests, summaries):
                summary.status = contest_phase(contest, now)
        return summaries

    @staticmethod
    async def _to_summary(repo: ContestRepository, contest: Contest) -> ContestSummary:
        counts = await repo.count_registrations([contest.id])
        problems = await repo.count_problems([contest.id])
        return ContestQueryCases._build_summary(contest, counts, problems)
    # ---------------- 管理 / 提交读视图 ----------------

    async def search_arrangeable_problems(
        self,
        user: User,
        *,
        contest_id: uuid.UUID,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[ContestProblemItemOut], int]:
        """编排页题目搜索：已发布全站公开题（不含私有），标题模糊。

        团队比赛编排额外放开本团队题目；仅比赛管理角色可调（编排是管理动作）。
        """
        contest = await self.require_manage(user, contest_id)
        rows, total = await self.repo.search_arrangeable(
            keyword=keyword,
            page=page,
            page_size=page_size,
            team_id=contest.team_id if contest.contest_type == ContestType.TEAM else None,
        )
        return [
            ContestProblemItemOut(
                problem_id=row.id,
                letter=None,
                score=0,
                sort_order=0,
                title=row.title,
                difficulty=row.difficulty,
            )
            for row in rows
        ], total

    async def list_team_contests(
        self,
        team_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        status: str | None,
        keyword: str | None = None,
        include_unlisted: bool = False,
    ) -> tuple[list[ContestSummary], int]:
        """团队比赛列表（团队空间端点用；成员校验由各域团队用例前置完成）。"""
        now = None if include_unlisted else _now()
        rows, total = await self.repo.list_team(
            team_id, page=page, page_size=page_size, status=status, keyword=keyword,
            include_unlisted=include_unlisted, now=now,
        )
        return await self._to_summaries(self.repo, rows, now=now), total

    async def list_manage(
        self,
        *,
        page: int,
        page_size: int,
        status: str | None,
        keyword: str | None = None,
        contest_type: ContestType | None = None,
    ) -> tuple[list[ContestSummary], int]:
        """管理视图：admin 全量比赛（contest_type 缺省 = 公开 + 团队全量），全部状态。"""
        rows, total = await self.repo.list_manage(
            page=page,
            page_size=page_size,
            status=status,
            keyword=keyword,
            owner_id=None,
            contest_type=contest_type,
        )
        return await self._to_summaries(self.repo, rows), total

    async def list_submissions(
        self, user: User, contest_id: uuid.UUID, *, page: int, page_size: int,
        keyword: str | None = None, language: str | None = None,
        status: str | None = None, problem_id: uuid.UUID | None = None,
    ) -> tuple[list[ContestSubmissionItem], int]:
        """管理者可查看全部；赛中报名者仅查看本人；授权用户赛后可查看全部正式提交。"""
        contest = await self._get_contest(contest_id)
        decision = await self._submission_access(contest, user)
        rows, total = await self.submissions.list_records_with_users(
            contest.id, page=page, page_size=page_size,
            include_pre=decision.can(Capability.MANAGE),
            own_user_id=None if decision.can(Capability.VIEW_ALL_SUBMISSIONS) else user.id,
            keyword=keyword, language=language, status=status, problem_id=problem_id,
        )
        problems = await self.repo.list_contest_problems(contest.id)
        letters = {cp.problem_id: cp.letter for cp, _problem in problems}
        titles = {problem.id: problem.title for _cp, problem in problems}
        return [
            ContestSubmissionItem(
                id=submission.id,
                user_id=submission.user_id,
                problem_id=submission.problem_id,
                letter=letters.get(submission.problem_id),
                problem_title=titles.get(submission.problem_id),
                language=submission.language,
                status=submission.status,
                score=submission.score,
                time_used_ms=submission.time_used_ms,
                memory_used_kb=submission.memory_used_kb,
                rule_type=submission.rule_type,
                contest_phase=submission.contest_phase,
                nickname=user_row.nickname,
                created_at=submission.created_at,
            )
            for submission, user_row in rows
        ], total

    async def get_visible_submission(
        self, user: User, contest_id: uuid.UUID, submission_id: uuid.UUID
    ) -> Submission:
        """比赛提交详情访问校验（窗口与归属），返回提交实体。"""
        contest = await self._get_contest(contest_id)
        decision = await self._submission_access(contest, user)
        submission = await self.submissions.get_contest_submission(
            contest.id, submission_id,
            include_pre=decision.can(Capability.MANAGE),
            own_user_id=None if decision.can(Capability.VIEW_ALL_SUBMISSIONS) else user.id,
        )
        if submission is None:
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        return submission

    async def get_submission_detail(
        self, user: User, contest_id: uuid.UUID, submission_id: uuid.UUID
    ) -> object:
        """比赛提交详情（统一入口）：窗口 / 归属校验后复用判题详情装配。"""
        submission = await self.get_visible_submission(user, contest_id, submission_id)
        return await self._require_submission_detail().build_detail(submission)

    async def cell_submissions(
        self, user: User, contest_id: uuid.UUID, cell_user_id: uuid.UUID, problem_id: uuid.UUID
    ) -> list[ContestSubmissionItem]:
        """榜单单格成功提交：该 (选手, 题目) 比赛内的 AC 提交（不含补题）。"""
        contest = await self._get_contest(contest_id)
        # 榜单单格仍与原策略一致，赛中仅管理者能查看。
        await self._contest_decision(user, contest, Action.LIST)
        contest_problem = await self.repo.get_contest_problem(contest.id, problem_id)
        if contest_problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        target = await self.db.get(User, cell_user_id)
        if target is None:
            return []
        problem = await self.db.get(Problem, problem_id)
        title = problem.title if problem is not None else None
        rows = await self.submissions.list_accepted_submissions(
            contest.id, cell_user_id, problem_id
        )
        return [
            ContestSubmissionItem(
                id=submission.id,
                user_id=submission.user_id,
                problem_id=submission.problem_id,
                letter=contest_problem.letter,
                problem_title=title,
                language=submission.language,
                status=submission.status,
                score=submission.score,
                time_used_ms=submission.time_used_ms,
                memory_used_kb=submission.memory_used_kb,
                rule_type=submission.rule_type,
                contest_phase=submission.contest_phase,
                nickname=target.nickname,
                created_at=submission.created_at,
            )
            for submission in rows
        ]
