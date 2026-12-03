from __future__ import annotations
import uuid
from datetime import datetime, timezone
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.core.redis import (
    TEAM_INVITE_KEY_PREFIX,
    redis_get_model,
)
from app.enums import (
    RoleCode,
    TeamApplicationStatus,
    TeamVisibility,
)
from app.models.user import User
from app.schemas.team import (
    TeamApplicationOut,
    TeamApplicationReview,
    TeamApplicationSubmit,
)
from app.services.team.common import (
    TeamInvitePayload,
)


class TeamApplicationCases:
    async def submit_application(self, user: User, team_id: uuid.UUID, body: TeamApplicationSubmit) -> None:
        """提交加入申请：公开团队可直接申请；私有团队须凭邀请链接（invite_token 必带且有效）；
        已入队或已有 pending 申请返回 3003。"""
        team = await self._active_team_or_error(team_id)
        if await self.teams.get_active_member(team.id, user.id) is not None:
            raise APIError(RESOURCE_DUPLICATE, "已是该团队成员", 409)
        if await self.teams.get_pending_application(team.id, user.id) is not None:
            raise APIError(RESOURCE_DUPLICATE, "已有待处理的加入申请", 409)
        invite_token = body.invite_token
        if TeamVisibility(team.visibility) == TeamVisibility.PRIVATE and not invite_token:
            raise APIError(AUTH_FORBIDDEN, "私有团队仅可通过邀请链接申请加入", 403)
        if invite_token:
            payload = await redis_get_model(
                f"{TEAM_INVITE_KEY_PREFIX}{invite_token}", TeamInvitePayload
            )
            if payload is None or payload.team_id != str(team.id):
                raise APIError(RESOURCE_NOT_FOUND, "邀请链接无效或已过期", 404)
        await self.teams.create_application(team.id, user.id, invite_token)

    async def list_applications(
        self, user: User, team_id: uuid.UUID, status: str | None, page: int, page_size: int
    ) -> tuple[list[TeamApplicationOut], int]:
        """申请列表（team_creator / team_admin；status 缺省 = pending）。"""
        team = await self._team_or_404(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        rows, total = await self.teams.list_applications(team.id, status, page, page_size)
        return [
            TeamApplicationOut(
                id=application.id,
                team_id=application.team_id,
                user_id=application.user_id,
                nickname=applicant.nickname,
                invite_token=application.invite_token,
                status=TeamApplicationStatus(application.status),
                applied_at=application.applied_at,
                reviewed_by=application.reviewed_by,
                reviewed_at=application.reviewed_at,
            )
            for application, applicant in rows
        ], total

    async def review_application(
        self, user: User, team_id: uuid.UUID, application_id: uuid.UUID, body: TeamApplicationReview
    ) -> None:
        """审批申请：通过 → 写在册成员 + team_member 授权；拒绝 → 仅记录状态（流程 3）。"""
        team = await self._team_or_404(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        application = await self.teams.get_application(application_id)
        if application is None or application.team_id != team.id:
            raise APIError(RESOURCE_NOT_FOUND, "申请不存在", 404)
        if application.status != TeamApplicationStatus.PENDING:
            raise APIError(RESOURCE_STATE_CONFLICT, "该申请已处理", 409)
        application.status = (
            TeamApplicationStatus.APPROVED if body.approve else TeamApplicationStatus.REJECTED
        )
        application.reviewed_by = user.id
        application.reviewed_at = datetime.now(timezone.utc)
        if body.approve:
            await self.teams.add_member(team.id, application.user_id)
            await self.roles.grant_team_role(application.user_id, team.id, RoleCode.TEAM_MEMBER)
        await self.db.flush()
