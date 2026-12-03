from __future__ import annotations
import logging
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from pydantic import BaseModel
from app.enums import UserStatus
from app.schemas.admin import SMTPConfig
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
