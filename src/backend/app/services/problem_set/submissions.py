"""题单域提交：题单内交题。"""
from __future__ import annotations
import uuid
from app.models.user import User
from app.schemas.judge import SubmissionCreate, SubmissionCreatedResponse
from app.schemas.problem_set import (
    ProblemSetSubmissionCreate,
)
from app.access import Action, ProblemGrant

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
            grant=ProblemGrant.global_set(user, problem_id, Action.SUBMIT),
        )
        await self._require_dispatcher().dispatch(submission)
        return SubmissionCreatedResponse(
            submission_id=str(submission.id), status=submission.status
        )

    
