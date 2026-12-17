"""个人中心「题目豁免入口」：本人提交过或已加入错题本的题目，允许跳过常规可见性读取详情。

错题本与最近提交共用该入口；仍走 ProblemDetailPort 统一装配，不复制题目可见性逻辑。
组织题额外要求当前仍是该组织成员，避免退组后继续读取组织题。
"""
from __future__ import annotations

import uuid

from sqlalchemy import select

from app.access import GATE_ORG, GATE_VISIBILITY
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import SubmitType
from app.models.judge import Submission
from app.models.problem import Problem, UserProblemBookmark
from app.models.user import User
from app.schemas.problem import ProblemDetail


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

        problem_row = (
            await self.db.execute(select(Problem.org_id).where(Problem.id == problem_id))
        ).first()
        if problem_row is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)

        org_id = problem_row[0]
        gates = {GATE_VISIBILITY}
        if org_id is not None:
            # 组织题豁免可见性，但组织成员门仍必须满足；退组/被移除后不再放行
            org_roles = await self.roles.get_org_role_codes(user.id, org_id)
            if not org_roles:
                raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
            gates.add(GATE_ORG)

        return await self._require_problem_detail().get_detail_view(
            problem_id, user, gates=frozenset(gates)
        )