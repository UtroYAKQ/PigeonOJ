"""比赛域提交：赛内交题与提交记录查询。"""
from __future__ import annotations
import uuid
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import (
    ProblemVisibility,
    SubmissionContextType,
)
from app.models.problem import Problem
from app.models.user import User
from app.access import Action, Capability
from app.schemas.judge import SubmissionCreatedResponse
from app.utils.datetime import ensure_utc as _aware, utcnow as _now

class ContestSubmissionCases:
    async def submit_problem(
        self,
        user: User,
        contest_id: uuid.UUID,
        problem_id: uuid.UUID,
        *,
        language: str,
        code: str,
    ) -> SubmissionCreatedResponse:
        """比赛交题（统一入口）：窗口校验 → 创建 contest 提交 → commit → 派发。

        判题协作者（ContestSubmissionPort / SubmissionDispatchPort）一律构造注入，方法体内
        不自构。赛中限报名者；赛后向所有登录用户开放补题（自动标记 is_after_contest，
        不计榜单，docs/contracts.md §9 第 6 条）；未报名者补题限公开题（按不存在处理）。
        """
        contest = await self._get_contest(contest_id)
        now = _now()
        await self._contest_decision(user, contest, Action.SUBMIT)
        if await self.repo.get_contest_problem(contest.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        problem_decision = await self._contest_decision(
            user, contest, Action.VIEW_PROBLEMS
        )
        if not problem_decision.can(Capability.VIEW_ALL_PROBLEMS):
            problem = await self.db.get(Problem, problem_id)
            if problem is None or problem.visibility != ProblemVisibility.PUBLIC:
                raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        after = now > _aware(contest.end_time)
        context_type = (
            SubmissionContextType.TEAM if contest.team_id else SubmissionContextType.GLOBAL
        )
        submission = await self._require_submitter().create_contest_submission(
            user,
            contest_id=contest.id,
            problem_id=problem_id,
            language=language,
            code=code,
            after_contest=after,
            rule_type=contest.rule_type,
            context_type=context_type,
            context_team_id=contest.team_id,
        )
        await self._require_dispatcher().dispatch(submission)
        return SubmissionCreatedResponse(
            submission_id=str(submission.id), status=submission.status
        )

    
