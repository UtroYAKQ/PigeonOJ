"""用户邮件发送：SMTP 投递与验证码邮件构建。"""
from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.schemas.admin import SMTPConfig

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
    text_body = f"你的验证码是 {code}（用途：{purpose}），请勿泄露给他人。"
    message.set_content(text_body)
    if html_template:
        html_body = html_template.replace("{code}", code).replace("{purpose}", purpose)
        message.add_alternative(html_body, subtype="html")
    return message