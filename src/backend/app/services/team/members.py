from __future__ import annotations
import uuid
from datetime import datetime, timezone
from app.access import Actor
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    RESOURCE_NOT_FOUND,
)
from app.enums import (
    RoleCode,
    TeamMemberStatus,
)
from app.models.user import User
from app.schemas.team import (
    TeamAdminFlag,
    TeamMemberNote,
    TeamMemberOut,
)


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
        if not (await Actor.load(user, global_roles=self.role_service)).is_admin:
            await self._require_team_roles(user, team.id, level="creator")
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
