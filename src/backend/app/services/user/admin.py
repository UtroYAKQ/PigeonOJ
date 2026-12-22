from __future__ import annotations
import uuid
from datetime import datetime, timedelta, timezone
from app.enums import RoleCode, UserStatus
from app.schemas.user import (
    UserPublic,
)
from app.schemas.admin import OnlineUserOut
from app.core.exceptions import (
    PARAM_FORMAT_INVALID,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
    APIError,
)
from app.core.dependency import invalidate_user_snapshot
from app.services.user.constants import (
    ONLINE_WINDOW_SECONDS,
    VALID_STATUS,
    logger,
)


class UserAdminCases:
    async def admin_list_online_users(
        self, page: int, page_size: int, keyword: str | None = None
    ) -> tuple[list[OnlineUserOut], int]:
        """在线用户面板：窗口内有活跃回写的有效会话（窗口 = 活跃节流 + 在线判定缓冲）。

        同设备去重后每会话即一台在线设备（一个用户可同时在线多台设备，分行展示）。
        keyword 非空时按昵称 / 邮箱模糊过滤。
        """
        rows, total = await self.sessions.list_online_sessions(
            ONLINE_WINDOW_SECONDS, page, page_size, keyword
        )
        role_map = await self.roles.get_global_role_codes_for_users([u.id for _s, u in rows])
        items = [
            OnlineUserOut(
                user_id=u.id,
                nickname=u.nickname,
                email=u.email,
                avatar_url=u.avatar_url,
                role=(role_map.get(u.id) or [None])[0],
                status=u.status,
                device_info=s.device_info,
                ip_address=s.ip_address,
                location=s.location,
                last_active_at=s.last_active_at,
                session_created_at=s.created_at,
            )
            for s, u in rows
        ]
        return items, total

    async def admin_list_users(
        self, page: int, page_size: int, keyword: str | None, status: str | None
    ) -> tuple[list[UserPublic], int]:
        if status and status not in VALID_STATUS:
            raise APIError(PARAM_FORMAT_INVALID, "状态取值不合法", 400)
        items, total = await self.users.list_page(page, page_size, keyword, status)
        roles_map = await self.roles.get_global_role_codes_for_users([u.id for u in items])
        user_list = []
        for u in items:
            public = UserPublic(
                id=u.id, email=u.email, email_verified=u.email_verified, nickname=u.nickname,
                avatar_url=u.avatar_url, signature=u.signature, theme=u.theme,
                editor_font_size=u.editor_font_size, editor_font_family=u.editor_font_family,
                editor_theme=u.editor_theme,
                status=u.status,
                frozen_until=u.frozen_until,
                last_login_at=u.last_login_at, created_at=u.created_at, updated_at=u.updated_at,
                roles=roles_map.get(u.id, []),
            )
            user_list.append(public)
        return user_list, total

    async def admin_set_roles(self, user_id: uuid.UUID, role_code: str) -> None:
        """全局角色授权（单一角色模型）：整体替换该用户唯一全局角色
        （写 user_roles，scope='global'、object_id=NULL），见 docs/contracts.md §12。"""
        target = await self.users.get_by_id(user_id)
        if target is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        if role_code not in (RoleCode.ADMIN, RoleCode.USER):
            raise APIError(PARAM_FORMAT_INVALID, f"角色不存在：{role_code}", 400)
        role = await self.roles.get_by_code(role_code)
        if role is None:
            raise APIError(PARAM_FORMAT_INVALID, f"角色不存在：{role_code}", 400)
        await self.roles.replace_global_roles(user_id, [role.id])

    async def admin_ban(self, user_id: uuid.UUID, _reason: str | None) -> None:
        await self._set_status(user_id, UserStatus.BANNED, "封禁")

    async def admin_unban(self, user_id: uuid.UUID) -> None:
        await self._set_status(user_id, UserStatus.ACTIVE, "解封")

    async def admin_freeze(self, user_id: uuid.UUID, _reason: str | None, *, duration_minutes: int = 15) -> None:
        """冻结 = 短时封禁：frozen_until = now + duration，到期自动恢复 active（users.md）。"""
        target = await self.users.get_by_id(user_id)
        if target is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        if target.status == UserStatus.DELETED:
            raise APIError(RESOURCE_STATE_CONFLICT, "已注销账号不可冻结", 409)
        target.status = UserStatus.FROZEN
        target.frozen_until = datetime.now(timezone.utc) + timedelta(minutes=duration_minutes)
        await self.db.flush()
        await invalidate_user_snapshot(user_id)
        logger.info("admin 冻结 user=%s -> frozen（%d 分钟）", user_id, duration_minutes)

    async def admin_unfreeze(self, user_id: uuid.UUID) -> None:
        target = await self.users.get_by_id(user_id)
        if target is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        if target.status == UserStatus.DELETED:
            raise APIError(RESOURCE_STATE_CONFLICT, "已注销账号不可解冻", 409)
        target.status = UserStatus.ACTIVE
        target.frozen_until = None
        await self.db.flush()
        await invalidate_user_snapshot(user_id)
        logger.info("admin 解冻 user=%s -> active", user_id)
