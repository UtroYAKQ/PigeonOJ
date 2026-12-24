"""验题流程操作：邀请载荷、验题提交、完成回写。"""
from __future__ import annotations

import uuid

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.core.redis import (
    VERIFY_INVITE_KEY_PREFIX,
    VERIFY_INVITE_PROBLEM_PREFIX,
    redis_delete,
    redis_get,
)
from app.enums import SubmissionStatus, SubmitType, VerificationStatus
from app.models.judge import Submission
from app.models.problem import ProblemVerification
from app.repositories.problem import ProblemRepository
from app.repositories.submission import SubmissionRepository
from app.repositories.verification import VerificationRepository
from app.services.problem.case_state import derive_case_status
from app.utils.datetime import utcnow


class VerifyInvitePayload(BaseModel):
    """验题邀请链接 Redis 载荷（verify_invite:<token>）。"""

    problem_id: str


async def get_pending_verification(
    db: AsyncSession, problem_id: uuid.UUID
) -> ProblemVerification | None:
    return await VerificationRepository(db).get_pending(problem_id)


async def attach_verification_code(
    db: AsyncSession,
    verification_id: uuid.UUID,
    user_id: uuid.UUID,
    code: str,
    language: str,
    *, problem_title_snapshot: str, sqlite_revision: int | None = None,
) -> Submission:
    repo = VerificationRepository(db)
    verification = await repo.get_by_id(verification_id)
    if verification is None:
        raise APIError(RESOURCE_NOT_FOUND, "验题记录不存在", 404)
    verification.code = code
    verification.language = language
    verification.verifier_id = user_id
    submission = Submission(
        user_id=user_id,
        problem_id=verification.problem_id,
        problem_title_snapshot=problem_title_snapshot,
        verification_id=verification_id,
        sqlite_revision=sqlite_revision,
        language=language,
        code=code,
        submit_type=SubmitType.VERIFY,
        status=SubmissionStatus.PENDING,
    )
    return await SubmissionRepository(db).create(submission)


async def complete_verification(
    db: AsyncSession,
    verification_id: uuid.UUID,
    *,
    passed: bool,
    verifier_id: uuid.UUID,
) -> None:
    repo = VerificationRepository(db)
    verification = await repo.get_by_id(verification_id)
    if verification is None:
        raise APIError(RESOURCE_NOT_FOUND, "验题记录不存在", 404)
    verification.status = (
        VerificationStatus.PASSED if passed else VerificationStatus.FAILED
    )
    verification.verifier_id = verifier_id
    verification.updated_at = utcnow()
    if passed:
        problem = await ProblemRepository(db).get_by_id(verification.problem_id)
        if problem is not None:
            # 验题与晋升解耦：通过仅打「已验待生效」标记，晋升由管理角色显式 apply
            problem.pending_verified = True
            problem.case_status = derive_case_status(problem)
            problem.verified_by = verifier_id
            problem.verified_at = utcnow()
            problem.updated_at = utcnow()
    # 验题结束（通过 / 失败）后回收邀请链接，避免悬挂失效链接
    token = await redis_get(f"{VERIFY_INVITE_PROBLEM_PREFIX}{verification.problem_id}")
    if token:
        await redis_delete(f"{VERIFY_INVITE_KEY_PREFIX}{token}")
        await redis_delete(f"{VERIFY_INVITE_PROBLEM_PREFIX}{verification.problem_id}")
    await db.flush()