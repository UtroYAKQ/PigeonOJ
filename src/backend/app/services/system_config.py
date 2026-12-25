"""系统配置读写服务：业务模块统一经本服务读取 KV 配置。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config_cache import (
    CategoryValidator, config_cache_pending, is_secret_config_key, read_config_categories, read_config_category,
)
from app.core.exceptions import APIError, PARAM_FORMAT_INVALID
from app.repositories.system_config import ConfigRepository
from app.schemas.admin import EmailCodePolicy, SMTPConfig, SiteBanner, SitePublicConfig

# 邮箱验证码安全策略默认值（docs/contracts.md §12 auth_email 域；可经系统配置覆盖）
EMAIL_CODE_DEFAULT = {
    "expire_seconds": 600,
    "resend_seconds": 60,
    "max_attempts": 5,
}

# SMTP 发信配置默认值（host 为空 = 未接入邮件服务，验证码打印到后端日志）
# SMTP 发信配置默认值（docs/contracts.md §12 auth_email.smtp 域；可经系统配置覆盖）
# 旧部署可能仅写入 email.smtp.use_ssl（bool），get_email_smtp_config 会向下兼容推导 smtp_mode。
EMAIL_SMTP_DEFAULT = {
    "host": "",
    "port": 0,  # 0 = 按 smtp_mode 自动推导端口；>0 为显式覆盖
    "username": "",
    "password": "",
    "sender": "",
    "smtp_mode": "ssl",
}

# smtp_mode → 默认端口（仅在 email.smtp.port 未显式配置即 0 时生效）
SMTP_MODE_DEFAULT_PORTS: dict[str, int] = {
    "ssl": 465,
    "starttls": 587,
    "plain": 25,
}

# 验证码邮件 HTML 正文默认模板。占位符：{code} 验证码、{purpose} 用途文案。
# 仅由管理员在系统配置中编辑，收件人侧不会被注入（code 为纯数字、purpose 取自固定枚举）。
EMAIL_CODE_HTML_TEMPLATE_DEFAULT = """\
<!doctype html>
<html lang="zh-CN">
  <body style="margin:0;background:#f4f6fb;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;">
    <div style="max-width:480px;margin:24px auto;background:#ffffff;border-radius:12px;overflow:hidden;box-shadow:0 4px 20px rgba(0,0,0,.08);">
      <div style="background:linear-gradient(135deg,#4f7cff,#6a5cff);padding:24px 28px;color:#fff;">
        <h1 style="margin:0;font-size:20px;">PigeonOJ</h1>
        <p style="margin:6px 0 0;opacity:.9;font-size:13px;">邮箱验证码</p>
      </div>
      <div style="padding:28px;">
        <p style="margin:0 0 16px;color:#333;font-size:15px;">你好，你的{purpose}验证码如下，请勿泄露给他人：</p>
        <div style="font-size:32px;font-weight:700;letter-spacing:6px;color:#4f7cff;text-align:center;padding:16px;background:#f4f7ff;border-radius:8px;">{code}</div>
        <p style="margin:16px 0 0;color:#888;font-size:12px;">若非本人操作，请忽略本邮件。验证码有效期较短，请及时使用。</p>
      </div>
      <div style="padding:14px 28px;background:#fafbff;color:#aaa;font-size:12px;text-align:center;">© PigeonOJ</div>
    </div>
  </body>
</html>
"""


COMMUNITY_FEATURE_SWITCHES_KEY = "community.feature_switches"
# 0062 已将代码广场的 codes 更名为 plaza；post 是初始种子中的旧键。
_COMMUNITY_SWITCH_ALIASES = {
    "plaza": ("codes", "post"),
    "comments": ("comment",),
    "solutions": ("solution",),
}


def normalize_community_feature_switches(value: Any) -> dict[str, Any]:
    """仅在管理写入边界规范化，防止旧页面将已迁移的键重新写成旧格式。"""
    if not isinstance(value, dict):
        raise APIError(PARAM_FORMAT_INVALID, "社区功能开关须为对象，且已知开关须为布尔值")
    result = value.copy()
    for key, aliases in _COMMUNITY_SWITCH_ALIASES.items():
        enabled = next((value[name] for name in (key, *aliases) if name in value), True)
        if not isinstance(enabled, bool):
            raise APIError(PARAM_FORMAT_INVALID, "社区功能开关须为对象，且已知开关须为布尔值")
        result[key] = enabled
        for alias in aliases:
            result.pop(alias, None)
    return result


@dataclass(frozen=True, slots=True)
class RegistrationPolicy:
    register_enabled: bool
    email_verify_enabled: bool
    email_code_policy: EmailCodePolicy | None


def _email_code_policy(kv: dict[str, Any]) -> EmailCodePolicy:
    return EmailCodePolicy(
        expire_seconds=int(kv.get("email.code.expire_seconds", EMAIL_CODE_DEFAULT["expire_seconds"])),
        resend_seconds=int(kv.get("email.code.resend_seconds", EMAIL_CODE_DEFAULT["resend_seconds"])),
        max_attempts=int(kv.get("email.code.max_attempts", EMAIL_CODE_DEFAULT["max_attempts"])),
    )


class ConfigService:
    """系统配置读取服务：业务模块统一经本类读取 KV 配置。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = ConfigRepository(db)

    async def get_category_configs(
        self, category: str, *, validate: CategoryValidator | None = None,
    ) -> dict[str, Any]:
        """读取完整分域配置快照（不含密码）；每次返回独立对象。"""
        async def load() -> dict[str, Any]:
            return await self.repo.values_by_category(category)

        if config_cache_pending(self.db, category):
            values = await load()
            if validate:
                validate(values)
            return values
        return await read_config_category(category, load, validate=validate)

    async def get_categories_configs(self, categories: list[str]) -> dict[str, dict[str, Any]]:
        """原子读取多个分域；部分缓存缺失时，整批回源一次 SQL。"""
        if any(config_cache_pending(self.db, category) for category in categories):
            return await self.repo.values_by_categories(categories)
        return await read_config_categories(categories, self.repo.values_by_categories)

    async def get_value(self, category: str, key: str, default: Any) -> Any:
        """读取系统配置；密码不进入共享缓存，缺失时返回调用方默认值。"""
        if is_secret_config_key(key):
            row = await self.repo.get(category, key)
            return row.config_value if row is not None else default
        return (await self.get_category_configs(category)).get(key, default)

    async def should_record_get_logs(self) -> bool:
        """是否记录 GET 请求日志（log.record_get_logs，默认记录；写操作不受影响）。"""
        return bool(await self.get_value("log", "log.record_get_logs", True))

    async def get_email_code_policy(self) -> EmailCodePolicy:
        """验证码安全策略使用统一共享配置缓存。"""
        return _email_code_policy(await self.get_category_configs("auth_email"))

    async def get_registration_policy(self) -> RegistrationPolicy:
        """注册和验证码策略与公开显示共用 Redis 优先的配置读取。"""
        values = await self.get_categories_configs(["site", "auth_email"])
        enabled = bool(values["site"].get("site.register_enabled", True))
        email = values["auth_email"]
        verify_enabled = bool(email.get("email.verify_enabled", True))
        return RegistrationPolicy(
            register_enabled=enabled,
            email_verify_enabled=verify_enabled,
            email_code_policy=_email_code_policy(email) if enabled and verify_enabled else None,
        )

    async def get_email_code_html_template(self) -> str | None:
        """验证码邮件 HTML 正文模板；为空（默认内置模板也未覆盖）时回退纯文本。

        占位符：{code} 验证码、{purpose} 用途文案。模板由管理员编辑，受信任。
        """
        value = await self.get_value(
            "auth_email", "email.template.code_html", EMAIL_CODE_HTML_TEMPLATE_DEFAULT
        )
        return value if value else None

    async def get_email_smtp_config(self) -> SMTPConfig:
        """SMTP 发信配置；host 为空表示未配置邮件服务。

        SMTP 凭据、主机、用户名在同一数据库语句快照中读取，避免新密码与旧主机混用；密码不进入 Redis。
        兼容旧部署：若未写入 email.smtp.smtp_mode，则按 legacy 的 email.smtp.use_ssl 推导
        （True → "ssl"，False → "starttls"）。
        """
        kv = await self.repo.values_by_category("auth_email", include_secrets=True)
        host = kv.get("email.smtp.host", EMAIL_SMTP_DEFAULT["host"])
        raw_port = kv.get("email.smtp.port", EMAIL_SMTP_DEFAULT["port"])
        username = kv.get("email.smtp.username", EMAIL_SMTP_DEFAULT["username"])
        password = kv.get("email.smtp.password", EMAIL_SMTP_DEFAULT["password"])
        sender = kv.get("email.smtp.sender", EMAIL_SMTP_DEFAULT["sender"])
        mode = kv.get("email.smtp.smtp_mode")
        if mode not in ("ssl", "starttls", "plain"):
            use_ssl = bool(kv.get("email.smtp.use_ssl", True))
            mode = "ssl" if use_ssl else "starttls"
        # 端口未显式配置（0/空）时按 smtp_mode 推导；>0 视为显式覆盖
        port = int(raw_port) if raw_port else 0
        if not port:
            port = SMTP_MODE_DEFAULT_PORTS[mode]
        return SMTPConfig(
            host=host,
            port=port,
            username=username,
            password=password,
            sender=sender,
            smtp_mode=mode,
        )


async def get_category_configs(
    db: AsyncSession, category: str, *, validate: CategoryValidator | None = None,
) -> dict[str, Any]:
    """读取分域共享快照；敏感密码不进入 Redis。"""
    return await ConfigService(db).get_category_configs(category, validate=validate)


# 公开站点配置默认值：未配置时返回，保证前端首屏有合理兜底
SITE_PUBLIC_DEFAULTS: dict[str, Any] = {
    "name": "PigeonOJ",
    "logo": "",
    "icp": "",
    "default_theme": "light",
    "register_enabled": True,
    "email_verify_enabled": True,
    "banners": [],
    "announcement": "",
}

# 首页轮播海报上限：防误配超大列表拖慢首屏（管理端为 JSON 文本编辑，无结构硬约束）
_SITE_BANNERS_MAX = 10


def _parse_banners(raw: Any) -> list[SiteBanner]:
    """解析 site.banners（JSONB 数组 [{image, title?, link?}]）：
    非 dict / 缺 image 的条目跳过，截断至上限。"""
    if not isinstance(raw, list):
        return []
    banners: list[SiteBanner] = []
    for item in raw[:_SITE_BANNERS_MAX]:
        try:
            banners.append(SiteBanner.model_validate(item))
        except ValidationError:
            continue
    return banners


async def get_site_public_configs(db: AsyncSession) -> SitePublicConfig:
    """公开站点配置（GET /site-config，未登录可读）：
    站点名 / Logo / ICP / 默认主题 / 注册开关 / 注册邮箱验证开关 / 首页轮播海报 / 系统公告。

    每个前端首屏都可复用共享分域快照，仅取公开字段。
    """
    service = ConfigService(db)
    values = await service.get_categories_configs(["site", "auth_email"])
    site, email = values["site"], values["auth_email"]
    announcement = site.get("site.announcement", SITE_PUBLIC_DEFAULTS["announcement"])
    return SitePublicConfig(
        name=site.get("site.name", SITE_PUBLIC_DEFAULTS["name"]),
        logo=site.get("site.logo", SITE_PUBLIC_DEFAULTS["logo"]),
        icp=site.get("site.icp", SITE_PUBLIC_DEFAULTS["icp"]),
        default_theme=site.get("site.default_theme", SITE_PUBLIC_DEFAULTS["default_theme"]),
        register_enabled=site.get("site.register_enabled", SITE_PUBLIC_DEFAULTS["register_enabled"]),
        banners=_parse_banners(site.get("site.banners", SITE_PUBLIC_DEFAULTS["banners"])),
        announcement=announcement if isinstance(announcement, str) else "",
        email_verify_enabled=email.get("email.verify_enabled", SITE_PUBLIC_DEFAULTS["email_verify_enabled"]),
    )
