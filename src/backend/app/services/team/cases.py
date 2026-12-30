"""团队域写操作：编辑 / 解散 / 成员 / 邀请 / 申请。"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel

from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.core.redis import (
    TEAM_INVITE_KEY_PREFIX,
    get_redis,
    redis_get_model,
    redis_set_model,
)
from app.enums import (
    RoleCode,
    TeamApplicationStatus,
    TeamMemberStatus,
    TeamStatus,
)
from app.models.inbox import SystemEvent
from app.models.user import User
from app.schemas.team import (
    TeamAdminFlag,
    TeamApplicationOut,
    TeamApplicationReview,
    TeamApplicationSubmit,
    TeamDetail,
    TeamInviteCreated,
    TeamInviteResolved,
    TeamMemberNote,
    TeamMemberOut,
    TeamUpdate,
)


class TeamCrudCases:
    async def update(self, user: User, team_id: uuid.UUID, patch: TeamUpdate) -> TeamDetail:
        """编辑团队信息（team_creator / team_admin；缺省不动）。"""
        team = await self._active_team_or_error(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        if patch.name is not None:
            team.name = patch.name
        if patch.description is not None:
            team.description = patch.description
        if patch.avatar_url is not None:
            team.avatar_url = patch.avatar_url
        if patch.visibility is not None:
            team.visibility = patch.visibility
        await self.db.flush()
        return await self.get_detail(user, team.id)

    async def disband(self, user: User, team_id: uuid.UUID) -> None:
        """解散团队（软解散，创建者或站点 admin 兜底）：清理全部团队授权与成员状态（数据所有权节）。"""
        team = await self._team_or_404(team_id)
        await self._require_team_control(user, team)
        if team.status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        team.status = TeamStatus.DISBANDED
        team.disbanded_at = datetime.now(timezone.utc)
        await self.roles.revoke_all_team_roles(team.id)
        await self.teams.exit_active_members([team.id], team.disbanded_at)


class TeamMemberCases:
    async def list_members(
        self,
        user: User,
        team_id: uuid.UUID,
        status: str | None,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[TeamMemberOut], int]:
        """成员列表（团队任意角色可查，docs/contracts.md §6；带创建者 / 管理员标记）。"""
        team = await self._team_or_404(team_id)
        await self._require_team_roles(user, team.id, level="member")
        return await self._assemble_members(team, status, page, page_size, keyword)

    async def admin_list_members(
        self,
        team_id: uuid.UUID,
        status: str | None,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[TeamMemberOut], int]:
        """成员列表（admin 管理视图，免团队成员校验）。"""
        team = await self._team_or_404(team_id)
        return await self._assemble_members(team, status, page, page_size, keyword)

    async def set_admin(self, user: User, team_id: uuid.UUID, target_uid: uuid.UUID, body: TeamAdminFlag) -> None:
        """分配 / 取消团队管理员（创建者或站点 admin；分配即写授权，取消即删除）。

        站点 admin 兜底（治理逃生门）：创建者不可转移且不可退出，账号缺失时
        团队将无人能任命管理员——admin 可代执行，避免孤儿团队（docs/contracts.md §6）。
        """
        team = await self._team_or_404(team_id)
        await self._require_team_control(user, team)
        if target_uid == team.creator_id:
            raise APIError(AUTH_FORBIDDEN, "创建者无需分配管理员", 403)
        member = await self.teams.get_active_member(team.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        if body.is_admin:
            await self.roles.grant_team_role(target_uid, team.id, RoleCode.TEAM_ADMIN)
        else:
            await self.roles.revoke_team_roles(target_uid, team.id, {RoleCode.TEAM_ADMIN})

    async def set_member_note(
        self, user: User, team_id: uuid.UUID, target_uid: uuid.UUID, body: TeamMemberNote
    ) -> None:
        """设置成员备注：本人可备注自己；团队创建者 / 管理员可备注任意成员。

        空串 / 空白视为清除备注（note 置 NULL）；备注只影响展示，无任何权限语义。
        """
        team = await self._team_or_404(team_id)
        if target_uid != user.id:
            await self._require_team_roles(user, team.id, level="admin")
        member = await self.teams.get_active_member(team.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        member.note = (body.note or "").strip() or None

    async def kick(self, user: User, team_id: uuid.UUID, target_uid: uuid.UUID) -> None:
        """踢出成员（team_creator / team_admin；清理成员状态与团队授权）。

        不可移除创建者（只能解散）；不可移除自己——退出走 exit 通道，
        避免 kicked 状态语义污染与授权误清（bugfix：管理员可自踢）。
        """
        team = await self._team_or_404(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        if target_uid == user.id:
            raise APIError(AUTH_FORBIDDEN, "不能移除自己，请使用退出团队", 403)
        if target_uid == team.creator_id:
            raise APIError(AUTH_FORBIDDEN, "不能移除团队创建者", 403)
        member = await self.teams.get_active_member(team.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        member.status = TeamMemberStatus.KICKED
        member.left_at = datetime.now(timezone.utc)
        await self.roles.revoke_team_roles(target_uid, team.id, {RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER})

    async def exit(self, user: User, team_id: uuid.UUID) -> None:
        """主动退出（成员本人；创建者不可退出，只能解散）。"""
        team = await self._team_or_404(team_id)
        if self._is_creator(team, user.id):
            raise APIError(AUTH_FORBIDDEN, "创建者不可退出团队，请解散团队", 403)
        member = await self.teams.get_active_member(team.id, user.id)
        if member is None:
            raise APIError(AUTH_FORBIDDEN, "非团队成员", 403)
        member.status = TeamMemberStatus.EXITED
        member.left_at = datetime.now(timezone.utc)
        await self.roles.revoke_team_roles(user.id, team.id, {RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER})


class TeamInvitePayload(BaseModel):
    """团队邀请链接 Redis 载荷（team:invite:<token>）。"""

    team_id: str


class TeamInviteCases:
    async def create_invite(self, user: User, team_id: uuid.UUID) -> TeamInviteCreated:
        """生成邀请链接令牌：写 Redis `team:invite:<token>`，TTL 取配置（默认 72h）。"""
        team = await self._active_team_or_error(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        token = secrets.token_hex(32)
        hours = int(await self.config.get_value("team", "invite.expire_hours", 72))
        expires_at = datetime.now(timezone.utc) + timedelta(hours=hours)
        await redis_set_model(
            f"{TEAM_INVITE_KEY_PREFIX}{token}",
            TeamInvitePayload(team_id=str(team.id)),
            max(hours * 3600, 1),
        )
        return TeamInviteCreated(token=token, expires_at=expires_at)

    async def resolve_invite(self, token: str) -> TeamInviteResolved:
        """解析邀请链接（public）：返回团队与有效期；无效 / 过期 3001，团队解散 3002。"""
        payload = await redis_get_model(f"{TEAM_INVITE_KEY_PREFIX}{token}", TeamInvitePayload)
        if payload is None:
            raise APIError(RESOURCE_NOT_FOUND, "邀请链接无效或已过期", 404)
        team = await self.teams.get_by_id(uuid.UUID(payload.team_id))
        if team is None or team.status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        ttl = int(await get_redis().ttl(f"{TEAM_INVITE_KEY_PREFIX}{token}"))
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(ttl, 1))
        return TeamInviteResolved(
            team_id=team.id, team_name=team.name, avatar_url=team.avatar_url, expires_at=expires_at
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
        if not invite_token:
            await self._require_team_apply(user, team)
        if invite_token:
            payload = await redis_get_model(
                f"{TEAM_INVITE_KEY_PREFIX}{invite_token}", TeamInvitePayload
            )
            if payload is None or payload.team_id != str(team.id):
                raise APIError(RESOURCE_NOT_FOUND, "邀请链接无效或已过期", 404)
        application = await self.teams.create_application(team.id, user.id, invite_token)
        recipients = await self.roles.get_active_team_manager_ids(team.id)
        await self.inbox.deliver_many(
            recipients - {user.id},
            SystemEvent(
                kind="team_join_requested",
                source_id=application.id,
                title=team.name,
                team_id=team.id,
            ),
        )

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
        """审批申请：通过 → 写在册成员 + team_member 授权；通过或拒绝均通知申请人。"""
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
        await self.inbox.deliver(
            application.user_id,
            SystemEvent(
                kind="team_join_approved" if body.approve else "team_join_rejected",
                source_id=application.id,
                title=team.name,
                team_id=team.id if body.approve else None,
            ),
        )
        await self.db.flush()