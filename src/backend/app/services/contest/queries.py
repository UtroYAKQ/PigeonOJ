"""比赛域查询：比赛中心、详情、赛内题目浏览。"""
from __future__ import annotations
import logging
import uuid
from dataclasses import replace
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import (
    ProblemVisibility,
    RegistrationStatus,
)
from app.services.access import AccessDecision, Action, Environment, Scope
from app.models.contest import Contest, ContestProblem
from app.models.problem import Problem
from app.models.user import User
from app.schemas.contest import (
    ContestDetail,
    ContestProblemItemOut,
    ContestSummary,
    MyContestItem,
)
from app.schemas.problem import ProblemDetail
from app.services.problem import to_problem_detail
from app.utils.datetime import ensure_utc as _aware, utcnow as _now
from app.services.contest.scoring import (
    _freeze_moment,
)

logger = logging.getLogger(__name__)



class ContestQueryCases:
    async def list_center(
        self, *, page: int, page_size: int, status: str | None, keyword: str | None = None
    ) -> tuple[list[ContestSummary], int]:
        rows, total = await self.repo.list_public(
            page=page, page_size=page_size, status=status, keyword=keyword
        )
        return await self._to_summaries(self.repo, rows), total

    async def get_detail(self, contest_id: uuid.UUID, viewer: User | None) -> ContestDetail:
        contest = await self._get_contest(contest_id)
        # 团队比赛：非团队成员不可见，全局 admin 只读兜底（docs/contracts.md §6）
        await self._ensure_team_view(contest, viewer)
        summary = await self._to_summary(self.repo, contest)
        now = _now()
        start = _aware(contest.start_time)
        end = _aware(contest.end_time)
        registration = (
            await self.repo.get_registration(contest.id, viewer.id) if viewer else None
        )
        my_status = registration.status if registration else None
        registered = my_status == RegistrationStatus.REGISTERED
        can_manage = await self._can_manage(viewer, contest)
        # 题目可见性：开赛后报名者 / 结束后所有人可见；比赛管理者赛前即可见（编排需要）
        can_view_problems = (start <= now and (registered or now >= end)) or can_manage
        items: list[ContestProblemItemOut] = []
        if can_view_problems:
            rows = await self._visible_problem_rows(contest, full_access=registered or can_manage)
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
        in_register_window = (
            _aware(contest.register_start_time) <= now <= _aware(contest.register_end_time)
        )
        return ContestDetail(
            **summary.model_dump(),
            my_registration=my_status,
            can_register=in_register_window and not registered,
            can_view_problems=can_view_problems,
            # 交题窗口与 submit_problem 端点一致：赛中限报名者，赛后对所有登录用户开放补题
            can_submit=start <= now and (registered or now > end),
            can_manage=can_manage,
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
        await self._ensure_problems_visible(contest, user)
        registered = await self._is_registered(contest, user)
        can_manage = await self._can_manage(user, contest)
        rows = await self._visible_problem_rows(contest, full_access=registered or can_manage)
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
        await self._ensure_problems_visible(contest, user)
        if await self.repo.get_contest_problem(contest.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        if not await self._has_full_problem_access(contest, user):
            problem = await self.db.get(Problem, problem_id)
            if problem is None or problem.visibility != ProblemVisibility.PUBLIC:
                raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        detail = await self._require_problem_detail().get_detail(
            problem_id, user, bypass_visibility=True
        )
        # 比赛作用域收紧（未结束隐藏标签/题解入口），资源判定已在 ProblemPolicy 完成
        decision = await self._contest_scope.apply(
            detail.decision or AccessDecision(),
            None,
            contest,
            Scope.contest(contest.id),
            Environment.for_contest(contest.status),
            Action.VIEW,
        )
        detail = replace(detail, decision=decision)
        return to_problem_detail(detail)

    async def list_my_contests(
        self, user: User, *, page: int, page_size: int, status: str | None,
        keyword: str | None = None,
    ) -> tuple[list[MyContestItem], int]:
        rows, total = await self.repo.list_user_registrations(
            user.id, page=page, page_size=page_size, status=status, keyword=keyword
        )
        summaries = await self._to_summaries(self.repo, [contest for _, contest in rows])
        items = [
            MyContestItem(
                **summary.model_dump(),
                my_registration=registration.status,
                team_id=contest.team_id,
            )
            for (registration, contest), summary in zip(rows, summaries)
        ]
        return items, total
