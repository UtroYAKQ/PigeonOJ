"""比赛域提交：赛内交题与提交记录查询。"""
from __future__ import annotations
import logging
import uuid
from app.core.exceptions import APIError, AUTH_FORBIDDEN, RESOURCE_NOT_FOUND
from app.enums import (
    ProblemVisibility,
    SubmissionContextType,
)
from app.models.judge import Submission
from app.models.problem import Problem
from app.models.user import User
from app.schemas.contest import (
    ContestSubmissionItem,
)
from app.schemas.judge import SubmissionCreatedResponse
from app.utils.datetime import ensure_utc as _aware, utcnow as _now

logger = logging.getLogger(__name__)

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

        判题协作者（ContestSubmitter / SubmissionDispatcher）一律构造注入，方法体内
        不自构。赛中限报名者；赛后向所有登录用户开放补题（自动标记 is_after_contest，
        不计榜单，docs/contracts.md §9 第 6 条）；未报名者补题限公开题（按不存在处理）。
        """
        contest = await self._get_contest(contest_id)
        now = _now()
        if now < _aware(contest.start_time):
            raise APIError(AUTH_FORBIDDEN, "比赛尚未开始，不可提交", 403)
        if now <= _aware(contest.end_time) and not await self._is_registered(contest, user):
            raise APIError(AUTH_FORBIDDEN, "未报名该比赛，比赛结束后开放补题", 403)
        if await self.repo.get_contest_problem(contest.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        if not await self._has_full_problem_access(contest, user):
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

    async def list_submissions(
        self, user: User, contest_id: uuid.UUID, *, page: int, page_size: int,
        keyword: str | None = None, language: str | None = None,
        status: str | None = None, problem_id: uuid.UUID | None = None,
    ) -> tuple[list[ContestSubmissionItem], int]:
        """比赛提交记录列表（管理角色随时可见；赛后向所有登录用户开放）。

        keyword 模糊匹配提交人昵称；language / status / problem_id 精确过滤。
        """
        contest = await self._get_contest(contest_id)
        await self._ensure_submissions_visible(contest, user)
        rows, total = await self.submissions.list_records_with_users(
            contest.id, page=page, page_size=page_size,
            keyword=keyword, language=language, status=status, problem_id=problem_id,
        )
        letters = {
            cp.problem_id: cp.letter
            for cp, _problem in await self.repo.list_contest_problems(contest.id)
        }
        return [
            ContestSubmissionItem(
                id=submission.id,
                problem_id=submission.problem_id,
                letter=letters.get(submission.problem_id),
                language=submission.language,
                status=submission.status,
                score=submission.score,
                time_used_ms=submission.time_used_ms,
                memory_used_kb=submission.memory_used_kb,
                rule_type=submission.rule_type,
                nickname=user_row.nickname,
                created_at=submission.created_at,
            )
            for submission, user_row in rows
        ], total

    async def get_visible_submission(
        self, user: User, contest_id: uuid.UUID, submission_id: uuid.UUID
    ) -> Submission:
        """比赛提交详情访问校验（窗口与归属），返回提交实体；装配由路由层复用判题服务。"""
        contest = await self._get_contest(contest_id)
        await self._ensure_submissions_visible(contest, user)
        submission = await self.submissions.get_contest_submission(contest.id, submission_id)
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
        """榜单单格成功提交：该 (选手, 题目) 比赛内的 AC 提交（不含补题），赛后向所有登录用户开放。"""
        contest = await self._get_contest(contest_id)
        await self._ensure_submissions_visible(contest, user)
        contest_problem = await self.repo.get_contest_problem(contest.id, problem_id)
        if contest_problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        target = await self.db.get(User, cell_user_id)
        if target is None:
            return []
        rows = await self.submissions.list_accepted_submissions(
            contest.id, cell_user_id, problem_id
        )
        return [
            ContestSubmissionItem(
                id=submission.id,
                problem_id=submission.problem_id,
                letter=contest_problem.letter,
                language=submission.language,
                status=submission.status,
                score=submission.score,
                time_used_ms=submission.time_used_ms,
                memory_used_kb=submission.memory_used_kb,
                rule_type=submission.rule_type,
                nickname=target.nickname,
                created_at=submission.created_at,
            )
            for submission in rows
        ]
