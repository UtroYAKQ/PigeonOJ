"""管理后台配置：列表查询、敏感值掩码与批量更新。"""
from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.user import User
from app.repositories.user import UserRepository
from app.repositories.sandbox_config import SandboxConfigRepository
from app.utils.datetime import utcnow
from app.repositories.system_config import ConfigRepository
from app.services.system_config import invalidate_config_cache
from app.schemas.admin import (
    ConfigItemOut,
    ConfigUpdateItem,
    LanguageRatio,
)
from app.core.exceptions import (
    RESOURCE_NOT_FOUND,
    PARAM_FORMAT_INVALID,
    APIError,
)

_PASSWORD_KEY_SUFFIX = ".password"
_PASSWORD_MASK = "******"
def _is_secret_key(config_key: str) -> bool:
    return config_key.endswith(_PASSWORD_KEY_SUFFIX)

class AdminConfigService:
    """管理后台专用的配置服务：在平台配置读取之上扩展列表查询与更新。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = ConfigRepository(db)
        self.sandboxes = SandboxConfigRepository(db)
        self.users = UserRepository(db)

    async def language_ratios(self, changes: list[LanguageRatio] | None = None) -> list[LanguageRatio]:
        rows = await self.sandboxes.list_languages()
        if changes:
            by_name = {row.language: row for row in rows}
            for item in changes:
                row = by_name.pop(item.language, None)
                if row is None:
                    raise APIError(PARAM_FORMAT_INVALID, "语言不存在或重复", 400)
                row.time_ratio = item.time_ratio
                row.memory_ratio = item.memory_ratio
                row.updated_at = utcnow()
            await self.db.flush()
        return [LanguageRatio.model_validate(row, from_attributes=True) for row in rows]

    async def list_configs(self, category: str | None) -> list[ConfigItemOut]:
        rows = await self.repo.list_by_category(category)
        # 修改人：关联 users 取昵称（updated_by 为 UUID）
        updater_ids = {r.updated_by for r in rows if r.updated_by}
        updater_names = await self.users.get_nicknames(list(updater_ids))
        return [
            ConfigItemOut(
                id=str(r.id),
                category=r.category,
                config_key=r.config_key,
                config_value=_PASSWORD_MASK
                if _is_secret_key(r.config_key) and r.config_value
                else r.config_value,
                description=r.description,
                updated_by=updater_names.get(r.updated_by) if r.updated_by else None,
                updated_at=r.updated_at.isoformat(),
            )
            for r in rows
        ]

    async def update_configs(self, admin: User, items: list[ConfigUpdateItem]) -> list[ConfigItemOut]:
        updated_keys: list[tuple[str, str]] = []
        rows = await self.repo.get_by_ids([item.id for item in items])
        by_id = {str(row.id): row for row in rows}
        for item in items:
            row = by_id.get(str(item.id))
            if row is None:
                raise APIError(RESOURCE_NOT_FOUND, f"配置不存在：{item.id}", 404)
            value = item.config_value
            # 敏感键：提交掩码值视为「未修改」，避免把密文回写覆盖真实值
            if _is_secret_key(row.config_key) and value == _PASSWORD_MASK:
                continue
            row.config_value = value
            row.updated_by = admin.id
            updated_keys.append((row.category, row.config_key))
        await self.db.flush()
        # 写后失效进程内配置缓存（ConfigService TTL 缓存与 /site-config 公共缓存）
        for category, config_key in updated_keys:
            invalidate_config_cache(category, config_key)
        return await self.list_configs(None)
