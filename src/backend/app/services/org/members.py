from __future__ import annotations
import uuid
from datetime import datetime, timezone
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    ORG_LAST_ADMIN,
    ORG_LAST_MEMBER,
    RESOURCE_NOT_FOUND,
)
from app.enums import (
    OrgMemberStatus,
    RoleCode,
)
from app.models.user import User
from app.schemas.org import (
    OrgAdminFlag,
    OrgMemberAdd,
    OrgMemberCandidateOut,
    OrgMemberNote,
    OrgMemberOut,
)
from app.utils.validation import validate_email


class OrgMemberCases:
    async def list_members(
        self,
        user: User,
        org_id: uuid.UUID,
        status: str | None,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[OrgMemberOut], int]:
        """成员列表（组织任意角色可查；站点 admin 免校验）。"""
        org = await self._org_or_404(org_id)
        await self._require_org_roles(user, org.id, level="member")
        return await self._assemble_members(org, status, page, page_size, keyword)

    async def admin_list_members(
        self,
        org_id: uuid.UUID,
        status: str | None,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[OrgMemberOut], int]:
        """成员列表（admin 管理视图，免成员校验）。"""
        org = await self._org_or_404(org_id)
        return await self._assemble_members(org, status, page, page_size, keyword)

    async def lookup_member_candidate(
        self, user: User, org_id: uuid.UUID, email: str
    ) -> list[OrgMemberCandidateOut]:
        """按邮箱精确查找可添加的组织成员（org_admin / 站点 admin；仅 active 用户）。

        只做邮箱精确匹配并返回最小公开字段，避免变成可枚举的模糊用户搜索。
        """
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level="admin")
        normalized = validate_email(email)
        target = await self.users.get_active_by_email(normalized)
        if target is None:
            return []
        member = await self.orgs.get_active_member(org.id, target.id)
        return [
            OrgMemberCandidateOut(
                id=target.id,
                email=target.email,
                nickname=target.nickname,
                avatar_url=target.avatar_url,
                is_member=member is not None,
            )
        ]

    async def add_members(self, user: User, org_id: uuid.UUID, body: OrgMemberAdd) -> None:
        """直接添加成员（org_admin 拉人，可批量；已在册跳过；激活组织成员授权）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level="admin")
        user_ids = list(dict.fromkeys(body.user_ids))
        active_ids = await self.users.list_active_ids(user_ids)
        missing = [uid for uid in user_ids if uid not in active_ids]
        if missing:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在或不可用", 404)
        await self.orgs.upsert_members(org.id, user_ids, added_by=user.id)
        await self.roles.grant_org_roles(user_ids, org.id, RoleCode.ORG_MEMBER)

    async def remove_member(self, user: User, org_id: uuid.UUID, target_uid: uuid.UUID) -> None:
        """移出成员（org_admin；清理成员状态与组织授权；最后一名 org_admin 3004 / 成员 3005）。"""
        org = await self._org_or_404(org_id)
        await self._require_org_roles(user, org.id, level="admin")
        if target_uid == user.id:
            raise APIError(AUTH_FORBIDDEN, "不能移除自己", 403)
        member = await self.orgs.get_active_member(org.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        # 行锁组织：最后一名管理员 / 成员判定与撤销必须串行，避免并发互删留下空组织
        await self.orgs.get_by_id_for_update(org.id)
        codes = set(await self.roles.get_org_role_codes(target_uid, org.id))
        if RoleCode.ORG_ADMIN in codes and await self.roles.count_org_admins(org.id, exclude_user_id=target_uid) == 0:
            raise APIError(ORG_LAST_ADMIN, "组织至少保留一名管理员", 409)
        if await self.orgs.count_active_members(org.id, exclude_user_id=target_uid) == 0:
            raise APIError(ORG_LAST_MEMBER, "组织至少保留一名成员", 409)
        member.status = OrgMemberStatus.REMOVED
        member.left_at = datetime.now(timezone.utc)
        await self.roles.revoke_org_roles(target_uid, org.id, {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER})

    async def set_admin(
        self, user: User, org_id: uuid.UUID, target_uid: uuid.UUID, body: OrgAdminFlag
    ) -> None:
        """授予 / 撤销组织管理员（org_admin 或站点 admin；最后一名 3004）。

        自我撤销保护：org_admin 不得撤销自己的管理员身份（避免误操作后失去管理权，
        需由其他组织管理员或站点 admin 代执行）；站点 admin 例外，可对任意成员执行
        （治理逃生门，与 teams 模块 creator 保护同语义，docs/contracts.md §5）。
        """
        org = await self._org_or_404(org_id)
        await self._require_org_roles(user, org.id, level="admin")
        member = await self.orgs.get_active_member(org.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        if target_uid == user.id and not await self._is_site_admin(user):
            raise APIError(AUTH_FORBIDDEN, "不能撤销自己的组织管理员身份", 403)
        # 行锁组织：撤销最后一名管理员的判定与撤销必须串行
        await self.orgs.get_by_id_for_update(org.id)
        if body.is_admin:
            await self.roles.grant_org_role(target_uid, org.id, RoleCode.ORG_ADMIN)
        else:
            if await self.roles.count_org_admins(org.id, exclude_user_id=target_uid) == 0:
                raise APIError(ORG_LAST_ADMIN, "组织至少保留一名管理员", 409)
            await self.roles.revoke_org_roles(target_uid, org.id, {RoleCode.ORG_ADMIN})

    async def set_member_note(
        self, user: User, org_id: uuid.UUID, target_uid: uuid.UUID, body: OrgMemberNote
    ) -> None:
        """设置成员备注：本人可备注自己；org_admin 可备注任意成员；空串 = 清除。"""
        org = await self._org_or_404(org_id)
        if target_uid != user.id:
            await self._require_org_roles(user, org.id, level="admin")
        member = await self.orgs.get_active_member(org.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        member.note = (body.note or "").strip() or None
