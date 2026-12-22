"""本人交互记录和当前练习权限须同时满足。"""
from __future__ import annotations

import uuid

from sqlalchemy import select

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import SubmitType
from app.models.judge import Submission
from app.models.problem import UserProblemBookmark
from app.models.user import User
from app.schemas.problem import ProblemDetail


class UserProblemEntryCases:
    async def get_entered_problem_detail(
        self, user: User, problem_id: uuid.UUID
    ) -> ProblemDetail:
        """本人提交过或收藏过的题目详情（错题本 / 最近提交的个人入口）。"""
        owned_submission = await self.db.scalar(
            select(Submission.id)
            .where(
                Submission.user_id == user.id,
                Submission.problem_id == problem_id,
                Submission.contest_phase.is_distinct_from("pre"),
                Submission.submit_type != SubmitType.VERIFY,
            )
            .limit(1)
        )
        if owned_submission is None:
            bookmarked = await self.db.scalar(
                select(UserProblemBookmark.id)
                .where(
                    UserProblemBookmark.user_id == user.id,
                    UserProblemBookmark.problem_id == problem_id,
                )
                .limit(1)
            )
            if bookmarked is None:
                raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)

        return await self._require_problem_detail().practice_detail(user, problem_id)
