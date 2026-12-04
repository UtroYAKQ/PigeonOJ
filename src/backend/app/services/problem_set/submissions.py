"""题单域提交：题单内交题与题目详情。"""
from __future__ import annotations
import uuid
from app.models.user import User
from app.schemas.judge import SubmissionCreate, SubmissionCreatedResponse
from app.schemas.problem import ProblemDetail
from app.schemas.problem_set import (
    ProblemSetSubmissionCreate,
)
from app.access import GATE_ORG, GATE_VISIBILITY
from app.services.problem import to_problem_detail

class ProblemSetSubmissionCases:

    async def create_set_submission(
        self,
        user: User,
        set_id: uuid.UUID,
        problem_id: uuid.UUID,
        body: ProblemSetSubmissionCreate,
    ) -> SubmissionCreatedResponse:
        """题单内交题（统一入口）：题单可见 + 归属校验 → 创建提交 → commit → 派发。

        与 POST /submissions 共用判题链路；题单门控通过后豁免题库私有可见性。
        """
        await self.ensure_set_problem(set_id, problem_id, user)
        submission = await self._require_submission_creator().create(
            user,
            SubmissionCreate(problem_id=problem_id, language=body.language, code=body.code),
            gates=frozenset({GATE_VISIBILITY, GATE_ORG}),
        )
        await self._require_dispatcher().dispatch(submission)
        return SubmissionCreatedResponse(
            submission_id=str(submission.id), status=submission.status
        )

    async def get_problem_detail(
        self, set_id: uuid.UUID, problem_id: uuid.UUID, viewer: User | None
    ) -> ProblemDetail:
        """题单内题目详情（统一入口）：归属校验通过后复用题库详情装配，
        结构与可见性门控与 GET /problems/{id} 完全一致（docs/contracts.md §8）。"""
        await self.ensure_set_problem(set_id, problem_id, viewer)
        # 私有题豁免：题单可见 + 归属校验即题目访问门（Environment.gates），
        # 创建者把私有题编入题单即视为通过题单分发
        detail = await self._require_problem_detail().get_detail(
            problem_id, viewer, gates=frozenset({GATE_VISIBILITY})
        )
        return to_problem_detail(detail)
