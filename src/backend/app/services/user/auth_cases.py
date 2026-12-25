from __future__ import annotations
import asyncio
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from app.enums import LoginAction, RoleCode, UserStatus
from app.models.user import User
from app.repositories.audit import write_login_log
from app.utils.geolocation import lookup_location_async
from app.utils.request_meta import format_device_info
from app.schemas.user import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    EmailCodeRequest,
    LoginRequest,
    LoginResult,
    RegisterRequest,
    ResetPasswordRequest,
)
from app.core.exceptions import (
    AUTH_INVALID_CREDENTIAL,
    PARAM_MISSING_REQUIRED,
    RATE_LIMITED,
    RATE_SEND_TOO_FREQUENT,
    REGISTER_DISABLED,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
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
    redis_incr,
    redis_set,
    redis_set_model,
)
from app.core.dependency import invalidate_user_snapshot
from app.utils.security import (
    DUMMY_PASSWORD_HASH,
    generate_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.utils.validation import normalize_email, validate_email, validate_nickname, validate_password
from app.services.user.auth_base import EmailCodePayload
from app.services.user.constants import (
    LOGIN_FAIL_MAX,
    LOGIN_FAIL_WINDOW_SECONDS,
    LOGIN_LOCK_SECONDS,
    SESSION_TTL_DAYS,
)


class AuthCases:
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

    async def register(self, req: RegisterRequest, ip: str | None, user_agent: str | None) -> None:
        # 站点注册开关（system_configs site.register_enabled）：关闭时直接拒绝，不消耗验证码
        registration = await self.config.get_registration_policy()
        if not registration.register_enabled:
            raise APIError(REGISTER_DISABLED, "当前站点未开放注册", 403)
        email = validate_email(req.email)
        validate_password(req.password)
        validate_nickname(req.nickname)
        # 邮箱验证开关（email.verify_enabled）：开启时校验验证码，关闭时跳过
        if registration.email_verify_enabled:
            if not req.code:
                raise APIError(PARAM_MISSING_REQUIRED, "请输入邮箱验证码", 400)
            policy = registration.email_code_policy
            assert policy is not None  # verification-enabled registration always includes its code policy
            await self._verify_code(email, "register", req.code, policy.max_attempts)

        if await self.users.get_by_email(email) is not None:
            await write_login_log(self.db, LoginAction.REGISTER, False, email=email, ip_address=ip,
                                  user_agent=user_agent, reason="邮箱已注册")
            raise APIError(RESOURCE_STATE_CONFLICT, "邮箱已注册", 409)

        password_hash = await asyncio.to_thread(hash_password, req.password)
        user = await self.users.create(email, password_hash, req.nickname.strip())
        # 默认角色 user
        await self.roles.grant_global_role(user.id, RoleCode.USER)
        await write_login_log(self.db, LoginAction.REGISTER, True, user_id=user.id, email=email,
                              ip_address=ip, user_agent=user_agent)

    async def login(self, req: LoginRequest, ip: str | None, user_agent: str | None) -> LoginResult:
        # 邮箱大小写不敏感：查库 / 失败计数 / 审计日志统一用规范化形式
        req.email = normalize_email(req.email)
        user = await self.users.get_by_email(req.email)
        fail_key = f"{LOGIN_FAIL_KEY_PREFIX}{req.email}"

        # 短时冻结门（先于密码校验）：登录失败超次 / 管理员冻结的账号在 frozen_until
        # 到期前拒绝一切登录；已到期则自动恢复 active 并放行本次登录（users.md「账号状态语义」）
        if user is not None and user.status == UserStatus.FROZEN:
            now = datetime.now(timezone.utc)
            if user.frozen_until is not None and user.frozen_until <= now:
                thawed = await self.users.thaw_expired_login_freeze(user.id, now)
                # 读取 SQL 更新或并发管理员操作后的真实状态；不写回旧 ORM 快照。
                await self.db.refresh(user, attribute_names=["status", "frozen_until"])
                if thawed:
                    await invalidate_user_snapshot(user.id)
            if user.status == UserStatus.FROZEN:
                await self._fail_login(
                    req=req, ip=ip, user_agent=user_agent, reason="账号临时冻结中",
                    error=APIError(RESOURCE_STATE_CONFLICT, "账号已临时冻结，请稍后再试或联系管理员", 409),
                    user_id=user.id,
                )

        password_ok = await asyncio.to_thread(
            verify_password,
            req.password,
            user.password if user is not None else DUMMY_PASSWORD_HASH,
        )
        if user is None or not password_ok:
            fails = await redis_incr(fail_key, LOGIN_FAIL_WINDOW_SECONDS)
            if fails >= LOGIN_FAIL_MAX:
                # 安全策略：失败超次 → 短时冻结落库（status=frozen + frozen_until，
                # 到期自动恢复；区别于管理员封禁 banned，docs/contracts.md §4）。
                # 失败计数同步清零，冻结到期后重新起算。
                frozen = False
                if user is not None and user.status == UserStatus.ACTIVE:
                    until = datetime.now(timezone.utc) + timedelta(seconds=LOGIN_LOCK_SECONDS)
                    frozen = await self.users.freeze_after_login_failures(user.id, until)
                    if frozen:
                        await invalidate_user_snapshot(user.id)
                await redis_delete(fail_key)
                await self._fail_login(
                    req=req, ip=ip, user_agent=user_agent, reason="登录失败超次，触发临时冻结" if frozen else "登录失败超次",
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
        await invalidate_user_snapshot(user.id)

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

    async def _revoke_sessions(self, user_id: uuid.UUID, keep_token: str | None = None) -> None:
        """改密 / 重置后撤销会话：keep_token 为空表示全部撤销，并清理 Redis 热点与节流缓存。"""
        sessions = await self.sessions.list_active_by_user(user_id)
        revoked = [s.token for s in sessions if not keep_token or s.token != keep_token]
        if keep_token:
            await self.sessions.delete_others_by_user(user_id, keep_token)
        else:
            await self.sessions.revoke_all_by_user(user_id, datetime.now(timezone.utc))
        for token_hash in revoked:
            await redis_delete(f"{SESSION_KEY_PREFIX}{token_hash}")
            await redis_delete(f"{SESSION_ACTIVE_KEY_PREFIX}{token_hash}")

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
        await self._revoke_sessions(user.id)
        await invalidate_user_snapshot(user.id)
        await write_login_log(self.db, LoginAction.RESET_PASSWORD, True, user_id=user.id, email=email,
                              ip_address=ip, user_agent=user_agent)

    async def change_password(
        self, user: User, req: ChangePasswordRequest, current_token_hash: str | None = None
    ) -> None:
        # 认证层可能返回 Redis 快照（不含密码）；改密必须用 DB 行校验原密码
        user = await self.db.get(User, user.id)
        if user is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        if not await asyncio.to_thread(verify_password, req.old_password, user.password):
            raise APIError(AUTH_INVALID_CREDENTIAL, "原密码错误", 401)
        validate_password(req.new_password)
        user.password = await asyncio.to_thread(hash_password, req.new_password)
        await self.db.flush()
        # 保留当前会话，撤销其他设备；拿不到当前 token 时按全部撤销处理（安全优先）
        await self._revoke_sessions(user.id, keep_token=current_token_hash or None)
        await invalidate_user_snapshot(user.id)

    async def change_email(self, user: User, req: ChangeEmailRequest, ip: str | None, user_agent: str | None) -> None:
        user = await self.db.get(User, user.id)
        if user is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        new_email = validate_email(req.new_email)
        policy = await self.config.get_email_code_policy()
        await self._verify_code(new_email, "change_email", req.code, policy.max_attempts)
        existing = await self.users.get_by_email(new_email)
        if existing is not None and existing.id != user.id:
            raise APIError(RESOURCE_STATE_CONFLICT, "该邮箱已被使用", 409)
        user.email = new_email
        user.email_verified = True
        await self.db.flush()
        await invalidate_user_snapshot(user.id)
        await write_login_log(self.db, LoginAction.CHANGE_EMAIL, True, user_id=user.id, email=new_email,
                              ip_address=ip, user_agent=user_agent)
