"""用户域服务：认证（注册/登录/会话/找回密码）、用户中心（资料/注销/会话管理）、用户管理。"""
from __future__ import annotations

import asyncio
import logging
import secrets
import smtplib
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from pydantic import BaseModel

from app.enums import LoginAction, RoleCode, UserStatus, UserRoleScope
from app.models.user import User, UserRole
from app.repositories.user import UserRepository, SessionRepository, RoleRepository
from app.repositories.audit import write_login_log
from app.utils.geolocation import lookup_location_async
from app.utils.pagination import PaginatedResponse
from app.utils.request_meta import format_device_info
from app.schemas.user import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    EmailCodeRequest,
    LoginRequest,
    LoginResult,
    ProfileUpdate,
    RegisterRequest,
    ResetPasswordRequest,
    SessionOut,
    UserLookupOut,
    UserPublic,
)
from app.schemas.admin import OnlineUserOut, SMTPConfig
from app.core.exceptions import (
    AUTH_INVALID_CREDENTIAL,
    PARAM_FORMAT_INVALID,
    PARAM_MISSING_REQUIRED,
    RATE_LIMITED,
    RATE_SEND_TOO_FREQUENT,
    REGISTER_DISABLED,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
    SYSTEM_UPSTREAM_FAILURE,
    APIError,
)
from app.core.redis import (
    EMAIL_CODE_KEY_PREFIX,
    EMAIL_RESEND_KEY_PREFIX,
    LOGIN_FAIL_KEY_PREFIX,
    SESSION_ACTIVE_KEY_PREFIX,
    SESSION_KEY_PREFIX,
    redis_delete,
    redis_get,
    redis_get_model,
    redis_incr,
    redis_set,
    redis_set_model,
)
from app.utils.security import generate_token, hash_password, hash_token, verify_password
from app.utils.validation import normalize_email, validate_email, validate_nickname, validate_password
from app.services.ports import UserViewPort
from app.services.system_config import ConfigService
from app.settings.config import get_settings
from app.core.storage import get_storage

logger = logging.getLogger(__name__)

VALID_STATUS = {s.value for s in UserStatus}

SESSION_TTL_DAYS = 30  # 会话有效期（天）
SESSION_ACTIVE_THROTTLE_SECONDS = 300  # 会话活跃回写节流窗口（秒）；「在线」判定同窗口
ONLINE_WINDOW_SECONDS = 600  # 在线用户面板窗口（秒）：节流 5min + 在线判定 5min 缓冲
LOGIN_FAIL_WINDOW_SECONDS = 900  # 登录失败计数窗口（15 分钟）
LOGIN_FAIL_MAX = 5  # 触发临时冻结的失败次数
LOGIN_LOCK_SECONDS = 900  # 短时冻结时长（15 分钟，frozen_until 到期自动恢复）


def _aware(value: datetime) -> datetime:
    """naive datetime 按 UTC 归一（DB 驱动可能返回 aware/naive，统一后比较）。"""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


async def _delete_site_avatar(avatar_url: str) -> None:
    """删除被替换的站内旧头像对象（best-effort：存储失败只记日志，不影响资料更新）。"""
    object_key = avatar_url.removeprefix("/api/v1/files/")
    try:
        await get_storage().delete(object_key)
    except Exception:  # noqa: BLE001 - 清理失败（含 MinIO 瞬断）不影响资料更新
        logger.warning("旧头像对象清理失败（忽略）：%s", object_key)


# SMTP 连接 / 读超时（秒）——同步发送在线程池执行，超时不宜过长以免拖垮线程池
_SMTP_TIMEOUT_SECONDS = 10


def _smtp_send(cfg: SMTPConfig, message: EmailMessage) -> None:
    """同步 SMTP 发送（在线程池中执行，避免阻塞事件循环）。

    smtp_mode:
      - "ssl": 隐式 TLS（SMTP_SSL）
      - "starttls": 明文连接后 STARTTLS 升级
      - "plain": 明文连接，不加密（仅内网可信场景）
    """
    if cfg.smtp_mode == "ssl":
        with smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=_SMTP_TIMEOUT_SECONDS) as server:
            if cfg.username:
                server.login(cfg.username, cfg.password)
            server.send_message(message)
    else:
        with smtplib.SMTP(cfg.host, cfg.port, timeout=_SMTP_TIMEOUT_SECONDS) as server:
            if cfg.smtp_mode == "starttls":
                server.starttls()
            if cfg.username:
                server.login(cfg.username, cfg.password)
            server.send_message(message)


def _build_code_email(
    cfg: SMTPConfig, email: str, purpose: str, code: str, html_template: str | None = None
) -> EmailMessage:
    subject = "PigeonOJ 邮箱验证码"
    sender = cfg.sender or cfg.username
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = email
    # 纯文本兜底（无 HTML 客户端 / 默认）
    text_body = f"你的验证码是 {code}（用途：{purpose}），请勿泄露给他人。"
    message.set_content(text_body)
    # HTML 卡片（占位符安全替换；code 为纯数字、purpose 取自固定枚举，无注入风险）
    if html_template:
        html_body = html_template.replace("{code}", code).replace("{purpose}", purpose)
        message.add_alternative(html_body, subtype="html")
    return message


class EmailCodePayload(BaseModel):
    """邮箱验证码 Redis 载荷（email:code:<email>:<purpose>）。"""

    code: str
    attempts: int = 0


class UserService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)
        self.roles = RoleRepository(db)

    # ---------------- 在线用户（admin 面板） ----------------

    async def admin_list_online_users(
        self, page: int, page_size: int, keyword: str | None = None
    ) -> PaginatedResponse[OnlineUserOut]:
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
        return PaginatedResponse[OnlineUserOut](items=items, total=total, page=page, page_size=page_size)

    # ---------------- 序列化 ----------------

    async def to_public(self, user: User) -> UserPublic:
        roles = await self.roles.get_global_role_codes(user.id)
        return UserPublic(
            id=user.id,
            email=user.email,
            email_verified=user.email_verified,
            nickname=user.nickname,
            avatar_url=user.avatar_url,
            signature=user.signature,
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

    # ---------------- 用户中心 ----------------

    async def get_me(self, user: User) -> UserPublic:
        return await self.to_public(user)

    async def update_profile(self, user: User, patch: ProfileUpdate) -> UserPublic:
        if patch.nickname is not None:
            validate_nickname(patch.nickname)
            user.nickname = patch.nickname.strip()
        if patch.signature is not None:
            if len(patch.signature) > 255:
                raise APIError(PARAM_FORMAT_INVALID, "个性签名过长（≤255）", 400)
            user.signature = patch.signature
        if patch.avatar_url is not None:
            # 统一形态：当前用户站内头像文件 URL 或可信外链；拒绝裸 oss_id 与越权路径（docs/contracts.md §4）
            site_prefix = f"/api/v1/files/users/{user.id}/avatar/"
            if not (
                patch.avatar_url.startswith(site_prefix)
                or patch.avatar_url.startswith(("http://", "https://"))
            ):
                raise APIError(PARAM_FORMAT_INVALID, "头像必须使用当前用户上传的站内文件 URL 或可信外链", 400)
            if len(patch.avatar_url) > 512:
                raise APIError(PARAM_FORMAT_INVALID, "头像地址过长（≤512）", 400)
            old_avatar = user.avatar_url
            user.avatar_url = patch.avatar_url
            # 换头像时清理被替换的站内旧头像对象，防孤儿对象无限累积
            if old_avatar and old_avatar != patch.avatar_url and old_avatar.startswith(site_prefix):
                await _delete_site_avatar(old_avatar)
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
        return await self.to_public(user)

    async def soft_delete(self, user: User, password: str) -> None:
        """软注销（docs/contracts.md §4）：status='deleted'，邮箱脱敏释放唯一约束。"""
        # bcrypt 为 CPU 密集操作，放线程池避免阻塞事件循环
        if not await asyncio.to_thread(verify_password, password, user.password):
            raise APIError(AUTH_INVALID_CREDENTIAL, "密码错误", 401)
        user.status = UserStatus.DELETED
        user.email = f"u{user.id}@invalid.local"
        user.email_verified = False
        # 撤销全部会话并清理 Redis 缓存
        sessions = await self.sessions.list_active_by_user(user.id)
        await self.sessions.revoke_all_by_user(user.id, datetime.now(timezone.utc))
        for s in sessions:
            await redis_delete(f"{SESSION_KEY_PREFIX}{s.token}")
        await self.db.flush()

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

    # ---------------- 用户管理（admin 调用） ----------------

    async def lookup_by_email(self, email: str) -> list[UserLookupOut]:
        """按邮箱精确查找 active 用户（admin 创建组织选择初始管理员用）。"""
        normalized = validate_email(email)
        stmt = select(User).where(
            func.lower(User.email) == normalized,
            User.status == UserStatus.ACTIVE,
        )
        target = (await self.db.execute(stmt)).scalar_one_or_none()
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

    async def admin_list_users(
        self, page: int, page_size: int, keyword: str | None, status: str | None
    ) -> PaginatedResponse[UserPublic]:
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
        return PaginatedResponse[UserPublic](items=user_list, total=total, page=page, page_size=page_size)

    async def admin_set_roles(self, user_id: uuid.UUID, role_code: str) -> None:
        """全局角色授权（单一角色模型）：整体替换该用户唯一全局角色
        （写 user_roles，scope='global'、object_id=NULL），见 docs/contracts.md §12。"""
        target = await self.users.get_by_id(user_id)
        if target is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        role = await self.roles.get_by_code(role_code)
        if role is None:
            raise APIError(PARAM_FORMAT_INVALID, f"角色不存在：{role_code}", 400)
        await self.roles.replace_global_roles(user_id, [role.id])

    async def _set_status(self, user_id: uuid.UUID, status: UserStatus, action_label: str) -> None:
        target = await self.users.get_by_id(user_id)
        if target is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        if target.status == UserStatus.DELETED:
            raise APIError(RESOURCE_STATE_CONFLICT, f"已注销账号不可{action_label}", 409)
        target.status = status
        await self.db.flush()
        logger.info("admin %s user=%s -> %s", action_label, user_id, status)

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
        logger.info("admin 解冻 user=%s -> active", user_id)


class AuthService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        config: ConfigService | None = None,
        user_view: UserViewPort | None = None,
    ) -> None:
        self.db = db
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)
        self.roles = RoleRepository(db)
        self.config = config or ConfigService(db)
        self._user_view = user_view

    def _require_user_view(self) -> UserViewPort:
        if self._user_view is None:
            raise RuntimeError("AuthService 未装配 UserViewPort（请经 deps Provider 构造）")
        return self._user_view

    # ---------------- 验证码 ----------------

    async def _send_email_code(self, email: str, purpose: str, code: str) -> None:
        """发送邮箱验证码：SMTP 已配置走真实发信，未配置（host 空）按环境兜底。

        - 生产环境：SMTP 未配置视为部署错误，直接报错，避免静默失败导致用户永远收不到验证码。
        - 开发/测试环境：将验证码打印到后端日志，供本地调试（返回成功）。
        """
        cfg = await self.config.get_email_smtp_config()
        if not cfg.host:
            if get_settings().environment == "production":
                raise APIError(SYSTEM_UPSTREAM_FAILURE, "邮件服务未配置，请联系管理员", 502)
            logger.warning("[email-code] purpose=%s email=%s code=%s（SMTP 未配置，开发期打印）", purpose, email, code)
            return
        sender = cfg.sender or cfg.username
        if not sender:
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "邮件发件人未配置", 502)
        html_template = await self.config.get_email_code_html_template()
        message = _build_code_email(cfg, email, purpose, code, html_template)
        try:
            await asyncio.to_thread(_smtp_send, cfg, message)
        except Exception as exc:  # noqa: BLE001 - 发信失败统一转为上游错误
            logger.exception("SMTP 邮件发送失败: host=%s port=%s mode=%s", cfg.host, cfg.port, cfg.smtp_mode)
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "邮件发送失败，请稍后重试", 502) from exc

    async def send_email_code(self, req: EmailCodeRequest, ip: str | None, user_agent: str | None) -> None:
        email = validate_email(req.email)
        policy = await self.config.get_email_code_policy()
        resend_key = f"{EMAIL_RESEND_KEY_PREFIX}{email}:{req.purpose}"
        if await redis_get(resend_key) is not None:
            raise APIError(RATE_SEND_TOO_FREQUENT, "发送过于频繁，请稍后再试", 429)

        code = f"{secrets.randbelow(1_000_000):06d}"
        code_key = f"{EMAIL_CODE_KEY_PREFIX}{email}:{req.purpose}"
        await redis_set_model(code_key, EmailCodePayload(code=code), policy.expire_seconds)
        await redis_set(resend_key, "1", policy.resend_seconds)
        await self._send_email_code(email, req.purpose, code)

    async def _verify_code(self, email: str, purpose: str, code: str, max_attempts: int) -> None:
        """校验验证码：一次性使用；错误超次删除并触发频控（users.md 安全策略）。"""
        code_key = f"{EMAIL_CODE_KEY_PREFIX}{email}:{purpose}"
        data = await redis_get_model(code_key, EmailCodePayload)
        if data is None:
            raise APIError(AUTH_INVALID_CREDENTIAL, "验证码已过期，请重新获取", 401)
        if data.attempts >= max_attempts:
            await redis_delete(code_key)
            raise APIError(RATE_LIMITED, "验证码错误次数过多，请重新获取", 429)
        if data.code != code:
            data.attempts += 1
            await redis_set_model(code_key, data, None)  # 保持原 TTL
            raise APIError(AUTH_INVALID_CREDENTIAL, "验证码错误", 401)
        await redis_delete(code_key)  # 一次性使用

    # ---------------- 注册 ----------------

    async def register(self, req: RegisterRequest, ip: str | None, user_agent: str | None) -> None:
        # 站点注册开关（system_configs site.register_enabled）：关闭时直接拒绝，不消耗验证码
        if not await self.config.get_value("site", "site.register_enabled", True):
            raise APIError(REGISTER_DISABLED, "当前站点未开放注册", 403)
        email = validate_email(req.email)
        validate_password(req.password)
        validate_nickname(req.nickname)
        # 邮箱验证开关（email.verify_enabled）：开启时校验验证码，关闭时跳过
        if await self.config.get_email_verify_enabled():
            if not req.code:
                raise APIError(PARAM_MISSING_REQUIRED, "请输入邮箱验证码", 400)
            policy = await self.config.get_email_code_policy()
            await self._verify_code(email, "register", req.code, policy.max_attempts)

        if await self.users.get_by_email(email) is not None:
            await write_login_log(self.db, LoginAction.REGISTER, False, email=email, ip_address=ip,
                                  user_agent=user_agent, reason="邮箱已注册")
            raise APIError(RESOURCE_STATE_CONFLICT, "邮箱已注册", 409)

        password_hash = await asyncio.to_thread(hash_password, req.password)
        user = await self.users.create(email, password_hash, req.nickname.strip())
        # 默认角色 user
        user_role = await self.roles.get_by_code(RoleCode.USER)
        if user_role is not None:
            self.db.add(UserRole(user_id=user.id, role_id=user_role.id, scope=UserRoleScope.GLOBAL, object_id=None))
        await self.db.flush()
        await write_login_log(self.db, LoginAction.REGISTER, True, user_id=user.id, email=email,
                              ip_address=ip, user_agent=user_agent)

    # ---------------- 登录 / 登出 ----------------

    async def _fail_login(
        self, *, req: LoginRequest, ip: str | None, user_agent: str | None,
        reason: str, error: APIError, user_id: uuid.UUID | None = None,
    ) -> None:
        """登录失败统一出口：写审计日志并显式提交（随后抛业务错误，get_db 会回滚未提交内容）。"""
        await write_login_log(self.db, LoginAction.LOGIN, False, user_id=user_id,
                              email=req.email, ip_address=ip, user_agent=user_agent, reason=reason)
        await self.db.commit()
        raise error

    async def login(self, req: LoginRequest, ip: str | None, user_agent: str | None) -> LoginResult:
        # 邮箱大小写不敏感：查库 / 失败计数 / 审计日志统一用规范化形式
        req.email = normalize_email(req.email)
        user = await self.users.get_by_email(req.email)
        fail_key = f"{LOGIN_FAIL_KEY_PREFIX}{req.email}"

        # 短时冻结门（先于密码校验）：登录失败超次 / 管理员冻结的账号在 frozen_until
        # 到期前拒绝一切登录；已到期则自动恢复 active 并放行本次登录（users.md「账号状态语义」）
        if user is not None and user.status == UserStatus.FROZEN:
            until = user.frozen_until
            expired = until is not None and until <= datetime.now(timezone.utc)
            if not expired:
                await self._fail_login(
                    req=req, ip=ip, user_agent=user_agent, reason="账号临时冻结中",
                    error=APIError(RESOURCE_STATE_CONFLICT, "账号已临时冻结，请稍后再试或联系管理员", 409),
                    user_id=user.id,
                )
            user.status = UserStatus.ACTIVE
            user.frozen_until = None
            await self.db.flush()

        if user is None or not await asyncio.to_thread(verify_password, req.password, user.password):
            fails = await redis_incr(fail_key, LOGIN_FAIL_WINDOW_SECONDS)
            if fails >= LOGIN_FAIL_MAX:
                # 安全策略：失败超次 → 短时冻结落库（status=frozen + frozen_until，
                # 到期自动恢复；区别于管理员封禁 banned，docs/contracts.md §4）。
                # 失败计数同步清零，冻结到期后重新起算。
                if user is not None:
                    user.status = UserStatus.FROZEN
                    user.frozen_until = datetime.now(timezone.utc) + timedelta(seconds=LOGIN_LOCK_SECONDS)
                await redis_delete(fail_key)
                await self._fail_login(
                    req=req, ip=ip, user_agent=user_agent, reason="登录失败超次，触发临时冻结",
                    error=APIError(RATE_LIMITED, "登录失败次数过多，请稍后再试", 429),
                    user_id=user.id if user else None,
                )
            await self._fail_login(
                req=req, ip=ip, user_agent=user_agent, reason="密码错误",
                error=APIError(AUTH_INVALID_CREDENTIAL, "邮箱或密码错误", 401),
                user_id=user.id if user else None,
            )

        if user.status == UserStatus.BANNED:
            await self._fail_login(req=req, ip=ip, user_agent=user_agent, reason="账号已封禁",
                                   error=APIError(RESOURCE_STATE_CONFLICT, "账号已封禁，请联系管理员", 409),
                                   user_id=user.id)
        if user.status == UserStatus.DELETED:
            await self._fail_login(req=req, ip=ip, user_agent=user_agent, reason="账号已注销",
                                   error=APIError(RESOURCE_STATE_CONFLICT, "账号已注销，请联系管理员", 409),
                                   user_id=user.id)

        await redis_delete(fail_key)  # 登录成功清零失败计数

        # 创建会话：token 哈希入库，原始 token 返回客户端
        raw_token = generate_token()
        token_hash = hash_token(raw_token)
        # 会话时间为 timestamptz：必须用 aware UTC（naive 会被 asyncpg 按本地时间误差编码）
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(days=SESSION_TTL_DAYS)
        # 同设备去重（users.md 关键流程 5）：同设备标识的旧有效会话立即失效，
        # 同一浏览器 / 设备恒只保留一个活跃会话；UA 无法识别（device_info=None）不参与去重。
        # 先建新会话再清理（排除新 token）：并发登录事务互不可见，「先查后建」双方都
        # 查不到对方未提交的会话而各建一个（同设备双会话残留 → 在线面板重复显示）；
        # 「先建后清」让后提交事务必然清掉先到会话，最终收敛为一台设备一个会话
        device_info = format_device_info(user_agent)
        location = await lookup_location_async(ip)
        await self.sessions.create(
            user_id=user.id, token_hash=token_hash, expires_at=expires_at,
            device_info=device_info, ip_address=ip, user_agent=user_agent,
            location=location,
        )
        # Redis 热点缓存（deps.py 校验使用）
        ttl = int((expires_at - now).total_seconds())
        await redis_set(f"{SESSION_KEY_PREFIX}{token_hash}", str(user.id), ttl)
        if device_info is not None:
            for stale in await self.sessions.list_valid_by_device(
                user.id, device_info, exclude_token=token_hash
            ):
                await self.sessions.revoke(stale, now)
                await redis_delete(f"{SESSION_KEY_PREFIX}{stale.token}")
        await self.users.touch_last_login(user, now)
        await write_login_log(self.db, LoginAction.LOGIN, True, user_id=user.id, email=req.email,
                              ip_address=ip, user_agent=user_agent)
        await self.db.flush()

        # 组装返回（含角色）
        public = await self._require_user_view().to_public(user)
        return LoginResult(token=raw_token, user=public)

    async def logout(self, raw_token: str | None, user: User, ip: str | None, user_agent: str | None) -> None:
        if raw_token:
            token_hash = hash_token(raw_token)
            session = await self.sessions.get_valid_by_token(token_hash, datetime.now(timezone.utc))
            if session is not None and session.user_id == user.id:
                # 退出登录：物理删除该会话记录，不留存（区别于管理端/注销的软撤销）
                await self.sessions.delete(session)
                await redis_delete(f"{SESSION_KEY_PREFIX}{token_hash}")
        await write_login_log(self.db, LoginAction.LOGOUT, True, user_id=user.id, email=user.email,
                              ip_address=ip, user_agent=user_agent)

    # ---------------- 找回密码 ----------------

    async def reset_password(self, req: ResetPasswordRequest, ip: str | None, user_agent: str | None) -> None:
        email = validate_email(req.email)
        validate_password(req.new_password)
        policy = await self.config.get_email_code_policy()
        await self._verify_code(email, "reset_password", req.code, policy.max_attempts)

        user = await self.users.get_by_email(email)
        if user is None or user.status == UserStatus.DELETED:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        user.password = await asyncio.to_thread(hash_password, req.new_password)
        await self.db.flush()
        await write_login_log(self.db, LoginAction.RESET_PASSWORD, True, user_id=user.id, email=email,
                              ip_address=ip, user_agent=user_agent)

    # ---------------- 修改密码 / 换绑邮箱（登录态） ----------------

    async def change_password(self, user: User, req: ChangePasswordRequest) -> None:
        if not await asyncio.to_thread(verify_password, req.old_password, user.password):
            raise APIError(AUTH_INVALID_CREDENTIAL, "原密码错误", 401)
        validate_password(req.new_password)
        user.password = await asyncio.to_thread(hash_password, req.new_password)
        await self.db.flush()

    async def change_email(self, user: User, req: ChangeEmailRequest, ip: str | None, user_agent: str | None) -> None:
        new_email = validate_email(req.new_email)
        policy = await self.config.get_email_code_policy()
        await self._verify_code(new_email, "change_email", req.code, policy.max_attempts)
        existing = await self.users.get_by_email(new_email)
        if existing is not None and existing.id != user.id:
            raise APIError(RESOURCE_STATE_CONFLICT, "该邮箱已被使用", 409)
        user.email = new_email
        user.email_verified = True
        await self.db.flush()
        await write_login_log(self.db, LoginAction.CHANGE_EMAIL, True, user_id=user.id, email=new_email,
                              ip_address=ip, user_agent=user_agent)
