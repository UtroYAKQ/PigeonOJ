from __future__ import annotations
import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from app.enums import UserStatus
from app.models.user import User
from app.schemas.user import (
    ProfileUpdate,
    SessionOut,
    UserLookupOut,
    UserPublic,
)
from app.core.exceptions import (
    AUTH_INVALID_CREDENTIAL,
    PARAM_FORMAT_INVALID,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
    APIError,
)
from app.core.redis import (
    SESSION_ACTIVE_KEY_PREFIX,
    SESSION_KEY_PREFIX,
    redis_delete,
)
from app.utils.security import verify_password
from app.utils.validation import validate_email, validate_nickname
from app.core.object_cleanup import schedule_object_cleanup
from app.core.dependency import invalidate_user_snapshot
from app.services.user.constants import SESSION_ACTIVE_THROTTLE_SECONDS
from app.utils.datetime import ensure_utc as _aware


def _delete_site_avatar(avatar_url: str) -> None:
    """登记被替换的站内旧头像：事务 commit 成功后再删除（回滚则保留）。"""
    object_key = avatar_url.removeprefix("/api/v1/files/")
    schedule_object_cleanup([object_key])


class UserProfileCases:
    async def to_public(self, user: User) -> UserPublic:
        roles = await self.roles.get_global_role_codes(user.id)
        return UserPublic(
            id=user.id,
            email=user.email,
            email_verified=user.email_verified,
            nickname=user.nickname,
            avatar_url=user.avatar_url,
            signature=user.signature,
            affiliation=user.affiliation,
            theme=user.theme,
            editor_font_size=user.editor_font_size,
            editor_font_family=user.editor_font_family,
            editor_theme=user.editor_theme,
            status=user.status,
            frozen_until=user.frozen_until,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
            updated_at=user.updated_at,
            roles=roles,
        )

    async def get_me(self, user: User) -> UserPublic:
        return await self.to_public(user)

    async def update_profile(self, user: User, patch: ProfileUpdate) -> UserPublic:
        # 认证层可能返回 Redis 快照（detached）；写路径必须以 DB 行为准
        user = await self.db.get(User, user.id)
        if user is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        if patch.nickname is not None:
            validate_nickname(patch.nickname)
            user.nickname = patch.nickname.strip()
        if patch.signature is not None:
            if len(patch.signature) > 255:
                raise APIError(PARAM_FORMAT_INVALID, "个性签名过长（≤255）", 400)
            user.signature = patch.signature
        if "affiliation" in patch.model_fields_set:
            user.affiliation = patch.affiliation
        if patch.avatar_url is not None:
            # 统一形态：当前用户站内头像文件 URL 或可信外链；拒绝裸 oss_id 与越权路径（docs/contracts.md §4）
            site_prefix = f"/api/v1/files/users/{user.id}/avatar/"
            blobs_prefix = "/api/v1/files/blobs/public/"
            if not (
                patch.avatar_url.startswith((site_prefix, blobs_prefix))
                or patch.avatar_url.startswith(("http://", "https://"))
            ):
                raise APIError(PARAM_FORMAT_INVALID, "头像必须使用当前用户上传的站内文件 URL 或可信外链", 400)
            if len(patch.avatar_url) > 512:
                raise APIError(PARAM_FORMAT_INVALID, "头像地址过长（≤512）", 400)
            old_avatar = user.avatar_url
            user.avatar_url = patch.avatar_url
            # 换头像时登记被替换的站内旧头像；共享 blob 由 storage_gc 统一回收
            if old_avatar and old_avatar != patch.avatar_url and old_avatar.startswith((site_prefix, blobs_prefix)):
                _delete_site_avatar(old_avatar)
        if patch.theme is not None:
            # theme 已由 schema 枚举校验（Theme），service 层不重复校验
            user.theme = patch.theme
        if patch.editor_font_size is not None:
            user.editor_font_size = patch.editor_font_size
        if patch.editor_font_family is not None:
            # font_family 已由 schema 枚举校验（EditorFontFamily）
            user.editor_font_family = patch.editor_font_family
        if patch.editor_theme is not None:
            # editor_theme 已由 schema 枚举校验（EditorTheme）
            user.editor_theme = patch.editor_theme
        await self.db.flush()
        await self.db.refresh(user)  # onupdate 生成 updated_at，需显式刷新（async 不支持隐式懒加载）
        await invalidate_user_snapshot(user.id)
        return await self.to_public(user)

    async def soft_delete(self, user: User, password: str) -> None:
        """软注销（docs/contracts.md §4）：status='deleted'，邮箱脱敏释放唯一约束。"""
        # 认证层可能返回 Redis 快照（不含密码）；注销校验必须用 DB 行
        user = await self.db.get(User, user.id)
        if user is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        # bcrypt 为 CPU 密集操作，放线程池避免阻塞事件循环
        if not await asyncio.to_thread(verify_password, password, user.password):
            raise APIError(AUTH_INVALID_CREDENTIAL, "密码错误", 401)
        user.status = UserStatus.DELETED
        user.email = f"u{user.id}@invalid.local"
        user.email_verified = False
        # 头像解绑后由 storage_gc 回收；用户名下仍被题面/内容引用的图片继续保留
        if user.avatar_url and user.avatar_url.startswith("/api/v1/files/"):
            _delete_site_avatar(user.avatar_url)
        user.avatar_url = None
        # 撤销全部会话并清理 Redis 缓存
        sessions = await self.sessions.list_active_by_user(user.id)
        await self.sessions.revoke_all_by_user(user.id, datetime.now(timezone.utc))
        for s in sessions:
            await redis_delete(f"{SESSION_KEY_PREFIX}{s.token}")
        await self.db.flush()
        await invalidate_user_snapshot(user.id)

    async def list_sessions(self, user: User, current_token_hash: str) -> list[SessionOut]:
        sessions = await self.sessions.list_active_by_user(user.id)
        items: list[SessionOut] = []
        for s in sessions:
            item = SessionOut.model_validate(s)
            item.current = s.token == current_token_hash
            # 在线判定与活跃节流窗口一致：5 分钟内有活动视为在线（当前会话恒在线）
            active_at = s.last_active_at
            if active_at is not None:
                ref = _aware(active_at)
                elapsed = datetime.now(ref.tzinfo) - ref
                item.online = item.current or elapsed <= timedelta(seconds=SESSION_ACTIVE_THROTTLE_SECONDS)
            items.append(item)
        return items

    async def revoke_other_sessions(self, user: User, current_token_hash: str) -> int:
        """下线其他设备：**物理删除**除当前会话外的全部会话行（与登出同语义，不留撤销记录），
        同步清 Redis 热点缓存与活跃节流标记，返回删除数。

        缓存 key 必须在删除前按当前有效会话收集（删除后 list 只剩当前会话，会漏删），
        漏删会导致被下线 token 经热点缓存继续认证。
        """
        others = [
            s.token
            for s in await self.sessions.list_active_by_user(user.id)
            if s.token != current_token_hash
        ]
        count = await self.sessions.delete_others_by_user(user.id, current_token_hash)
        for token_hash in others:
            await redis_delete(f"{SESSION_KEY_PREFIX}{token_hash}")
            await redis_delete(f"{SESSION_ACTIVE_KEY_PREFIX}{token_hash}")
        return count

    async def revoke_session(self, user: User, session_id: uuid.UUID, current_token_hash: str) -> None:
        session = await self.sessions.get_by_id(session_id)
        if session is None or session.user_id != user.id:
            raise APIError(RESOURCE_NOT_FOUND, "会话不存在", 404)
        if session.token == current_token_hash:
            raise APIError(RESOURCE_STATE_CONFLICT, "不能撤销当前会话", 409)
        await self.sessions.revoke(session, datetime.now(timezone.utc))
        await redis_delete(f"{SESSION_KEY_PREFIX}{session.token}")

    async def lookup_by_email(self, email: str) -> list[UserLookupOut]:
        """按邮箱精确查找 active 用户（admin 创建组织选择初始管理员用）。"""
        normalized = validate_email(email)
        target = await self.users.get_active_by_email(normalized)
        if target is None:
            return []
        return [
            UserLookupOut(
                id=target.id,
                email=target.email,
                nickname=target.nickname,
                avatar_url=target.avatar_url,
            )
        ]
