from __future__ import annotations
from app.core.exceptions import (
    APIError,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
)
from app.enums import (
    ReportTargetType,
)
from app.models.admin import Report
from app.models.user import User
from app.schemas.community import (
    ReportCreate,
)
from app.services.community.support import (
    REPORT_CREATE_COOLDOWN_SECONDS,
    _claim_cooldown,
)


class ReportCases:
    async def create_report(self, user: User, body: ReportCreate) -> None:
        # 目标存在性：P1 校验题解 / 广场内容 / 评论；其余类型交由治理端人工核对（community.md）
        if body.target_type == ReportTargetType.SOLUTION:
            if await self.solutions.get_by_id(body.target_id) is None:
                raise APIError(RESOURCE_NOT_FOUND, "举报目标不存在", 404)
        elif body.target_type == ReportTargetType.PLAZA_POST:
            if await self.plaza_posts.get_by_id(body.target_id) is None:
                raise APIError(RESOURCE_NOT_FOUND, "举报目标不存在", 404)
        elif body.target_type == ReportTargetType.COMMENT:
            if await self.comments.get_by_id(body.target_id) is None:
                raise APIError(RESOURCE_NOT_FOUND, "举报目标不存在", 404)
        elif body.target_type == ReportTargetType.MESSAGE:
            if not await self.inbox.received(user.id, body.target_id):
                raise APIError(RESOURCE_NOT_FOUND, "举报目标不存在", 404)
        if await self.reports.get_pending_duplicate(user.id, body.target_type, body.target_id):
            raise APIError(RESOURCE_DUPLICATE, "该内容已有待处理的举报", 409)
        await _claim_cooldown("report", user.id, REPORT_CREATE_COOLDOWN_SECONDS)
        await self.reports.create(
            Report(
                reporter_id=user.id,
                target_type=body.target_type,
                target_id=body.target_id,
                reason=body.reason,
            )
        )
