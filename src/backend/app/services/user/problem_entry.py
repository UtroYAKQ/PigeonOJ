"""个人中心「题目豁免入口」：本人有提交或收藏的题目，允许跳过常规可见性读取详情。

错题本与最近提交共用该入口；仅放行「本人交互过」的题目，仍走 ProblemDetailPort
统一装配，不复制题目可见性逻辑。
"""
from __future__ import annotations

import uuid

from sqlalchemy import select

from app.access import GATE_ORG, GATE_VISIBILITY
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import SubmitType
from app.models.judge import Submission
from app.models.problem import UserProblemBookmark
from app.models.user import User
from app.schemas.problem import ProblemDetail


_ENTRY_GATES = frozenset({GATE_VISIBILITY, GATE_ORG})


class UserProblemEntryCases:
    async def get_entered_problem_detail(
        self, user: User, problem_id: uuid.UUID
    ) -> ProblemDetail:
        """本人提交过或收藏过的题目详情（错题本 / 最近提交的豁免入口）。"""
        owned_submission = await self.db.scalar(
            select(Submission.id)
            .where(
                Submission.user_id == user.id,
                Submission.problem_id == problem_id,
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
        detail = await self._require_problem_detail().get_detail_view(
            problem_id, user, gates=_ENTRY_GATES
        )
        return detail  # type: ignore[return-value]