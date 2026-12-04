from __future__ import annotations
import asyncio
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.enums import LoginAction
from app.repositories.role import RoleRepository
from app.repositories.session import SessionRepository
from app.repositories.user import UserRepository
from app.repositories.audit import write_login_log
from app.schemas.user import (
    LoginRequest,
)
from app.core.exceptions import (
    AUTH_INVALID_CREDENTIAL,
    RATE_LIMITED,
    SYSTEM_UPSTREAM_FAILURE,
    APIError,
)
from app.core.redis import (
    EMAIL_CODE_KEY_PREFIX,
    redis_delete,
    redis_get_model,
    redis_set_model,
    redis_ttl,
)
from pydantic import BaseModel

from app.services.ports import UserViewPort
from app.services.system_config import ConfigService
from app.settings.config import get_settings
from app.services.user.constants import logger
from app.services.user.email import _build_code_email, _smtp_send


class EmailCodePayload(BaseModel):
    """邮箱验证码 Redis 载荷（email:code:<email>:<purpose>）。"""

    code: str
    attempts: int = 0


class AuthBase:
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

    async def _fail_login(
        self, *, req: LoginRequest, ip: str | None, user_agent: str | None,
        reason: str, error: APIError, user_id: uuid.UUID | None = None,
    ) -> None:
        """登录失败统一出口：写审计日志并显式提交（随后抛业务错误，get_db 会回滚未提交内容）。"""
        await write_login_log(self.db, LoginAction.LOGIN, False, user_id=user_id,
                              email=req.email, ip_address=ip, user_agent=user_agent, reason=reason)
        await self.db.commit()
        raise error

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
            ttl = await redis_ttl(code_key)
            if ttl > 0:
                await redis_set_model(code_key, data, ttl)  # 保留原 TTL，错误不改有效期
            else:
                await redis_delete(code_key)
            raise APIError(AUTH_INVALID_CREDENTIAL, "验证码错误", 401)
        await redis_delete(code_key)  # 一次性使用
