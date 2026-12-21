from __future__ import annotations
import secrets
import uuid
from datetime import timedelta
from app.enums import (
    SubmissionStatus,
    SubmitType,
)
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.access import AccessRequest, Action, PolicySet, require
from app.core.redis import (
    VERIFY_INVITE_KEY_PREFIX,
    VERIFY_INVITE_PROBLEM_PREFIX,
    get_redis,
    redis_get,
    redis_get_model,
    redis_set,
    redis_set_model,
)
from app.models.problem import (
    ProblemVerification,
)
from app.models.judge import Submission
from app.schemas.problem import (
    TagPublic,
    VerificationInitOut,
    VerificationInviteLink,
    VerificationInviteOut,
)
from app.utils.datetime import utcnow
from app.services.problem.support import bump_counters

from app.services.problem.verification_ops import VerifyInvitePayload, complete_verification


class ProblemVerificationCases:
    async def _load_invite(self, problem_id: uuid.UUID) -> VerificationInviteLink | None:
        """返回题目当前有效的验题邀请链接（基于 Redis 反向索引）；无或已失效返回 None。"""
        token = await redis_get(f"{VERIFY_INVITE_PROBLEM_PREFIX}{problem_id}")
        if not token:
            return None
        payload = await redis_get_model(f"{VERIFY_INVITE_KEY_PREFIX}{token}", VerifyInvitePayload)
        if payload is None:
            return None
        remaining = await get_redis().ttl(f"{VERIFY_INVITE_KEY_PREFIX}{token}")
        if not isinstance(remaining, int) or remaining <= 0:
            return None
        return VerificationInviteLink(token=token, expires_at=utcnow() + timedelta(seconds=remaining))

    async def get_verification_invite(self, user: object, problem_id: uuid.UUID) -> VerificationInviteLink | None:
        """查询题目当前有效的验题邀请链接（含权限校验）；无或已失效返回 None。"""
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        await require(
            PolicySet(self._policy),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=problem,
                action=Action.MANAGE,
            ),
        )
        return await self._load_invite(problem_id)

    async def authorize_verify_submission(
        self, user: object, problem_id: uuid.UUID, invite_token: str | None
    ) -> None:
        """验题提交鉴权：持有效邀请链接（bearer）或具备题目管理权限，二者其一。

        链接不绑定具体验题人——发给谁由出题人负责；无链接时只允许
        出题人 / 组织管理员 / 系统管理员自行验题。
        """
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        token = (invite_token or "").strip()
        if token:
            key = f"{VERIFY_INVITE_KEY_PREFIX}{token}"
            payload = await redis_get_model(key, VerifyInvitePayload)
            if payload is None or payload.problem_id != str(problem_id):
                raise APIError(AUTH_FORBIDDEN, "邀请链接无效或已过期", 403)
            remaining = await get_redis().ttl(key)
            if remaining is not None and remaining < 0:
                raise APIError(AUTH_FORBIDDEN, "邀请链接无效或已过期", 403)
            return
        await require(
            PolicySet(self._policy),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=problem,
                action=Action.MANAGE,
            ),
        )

    async def init_verification(self, user: object, problem_id: uuid.UUID, invite_expires_hours: int | None) -> VerificationInitOut:
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        await require(
            PolicySet(self._policy),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=problem,
                action=Action.MANAGE,
            ),
        )
        pending = await self.verifications.get_pending(problem_id)

        # 自行验题：复用进行中的验题记录（若有），否则新建空白记录
        if invite_expires_hours is None:
            if pending is None:
                pending = await self.verifications.create(ProblemVerification(problem_id=problem_id))
            return VerificationInitOut(verification_id=str(pending.id), invite=None)

        # 生成邀请链接：若已有有效链接，直接复用，避免重复创建
        existing = await self._load_invite(problem_id)
        if existing is not None:
            if pending is None:
                pending = await self.verifications.create(ProblemVerification(problem_id=problem_id))
            return VerificationInitOut(verification_id=str(pending.id), invite=existing)

        token = secrets.token_urlsafe(32)[:64]
        ttl_seconds = int(invite_expires_hours * 3600)
        await redis_set_model(
            f"{VERIFY_INVITE_KEY_PREFIX}{token}",
            VerifyInvitePayload(problem_id=str(problem_id)),
            ttl_seconds=ttl_seconds,
        )
        await redis_set(
            f"{VERIFY_INVITE_PROBLEM_PREFIX}{problem_id}",
            token,
            ttl_seconds=ttl_seconds,
        )
        if pending is None:
            pending = await self.verifications.create(ProblemVerification(problem_id=problem_id))
        invite = VerificationInviteLink(token=token, expires_at=utcnow() + timedelta(seconds=ttl_seconds))
        return VerificationInitOut(verification_id=str(pending.id), invite=invite)

    async def resolve_invite(self, token: str) -> VerificationInviteOut:
        """解析验题邀请链接（数据源 Redis；返回题面与样例，不含正式测试点内容与题解）。"""
        payload = await redis_get_model(f"{VERIFY_INVITE_KEY_PREFIX}{token}", VerifyInvitePayload)
        if payload is None:
            raise APIError(RESOURCE_NOT_FOUND, "邀请链接无效", 404)
        try:
            problem_id = uuid.UUID(payload.problem_id)
        except ValueError as exc:
            raise APIError(RESOURCE_NOT_FOUND, "邀请链接无效", 404) from exc
        remaining = await get_redis().ttl(f"{VERIFY_INVITE_KEY_PREFIX}{token}")
        if remaining is not None and remaining < 0:
            raise APIError(RESOURCE_STATE_CONFLICT, "邀请链接已失效", 409)
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        tags = await self.tags.tags_for(problem.id)
        return VerificationInviteOut(
            problem_id=str(problem.id),
            problem_title=problem.title,
            allowed_languages=problem.pending_languages or problem.allowed_languages,
            has_sqlite_standard=bool(problem.pending_sqlite_standards or problem.sqlite_standards),
            expires_at=utcnow() + timedelta(seconds=remaining)
            if isinstance(remaining, int) and remaining > 0
            else None,
            background=problem.background,
            description=problem.description,
            input_description=problem.input_description,
            output_description=problem.output_description,
            note=problem.note,
            tags=[TagPublic.model_validate(t) for t in tags],
            time_limit_ms=problem.time_limit_ms,
            memory_limit_mb=problem.memory_limit_mb,
            samples=self._samples_view(problem),
        )

    async def on_submission_finalized(self, submission: Submission, status: str) -> None:
        """判题终态回写端口：通过率计数 + 验题状态机推进（judge 上下文唯一入口）。

        - 验题提交：无论终态如何都推进验题状态机（system_error 视为未通过）
        - 练习/比赛提交：回写通过率计数；verify（非真实作答）与 system_error（平台故障）不计入
          （docs/contracts.md §10.13）
        """
        if submission.contest_phase == "pre":
            return
        if submission.submit_type == SubmitType.VERIFY:
            if submission.verification_id:
                await complete_verification(
                    self.db,
                    submission.verification_id,
                    passed=status == SubmissionStatus.ACCEPTED,
                    verifier_id=submission.user_id,
                )
            return
        if status == SubmissionStatus.SYSTEM_ERROR:
            return
        await bump_counters(
            self.db, submission.problem_id, accepted=status == SubmissionStatus.ACCEPTED
        )
