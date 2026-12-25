"""管理后台配置：列表查询、敏感值掩码与批量更新。"""
from __future__ import annotations

import json
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified
from app.core.config_cache import commit_config_writes, is_secret_config_key, schedule_config_cache_sync
from app.models.user import User
from app.schemas.sandbox import LANGUAGE_CONFIG_CATEGORY, LANGUAGE_CONFIG_KEY, LanguageConfig
from app.services.sandbox_config import load_sandbox_snapshot, parse_language_configs, validate_sandbox_control
from app.repositories.user import UserRepository
from app.utils.datetime import utcnow
from app.repositories.system_config import ConfigRepository
from app.services.system_config import (
    COMMUNITY_FEATURE_SWITCHES_KEY,
    ConfigService,
    normalize_community_feature_switches,
)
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

_PASSWORD_MASK = "******"

class AdminConfigService:
    """管理后台专用的配置服务：在平台配置读取之上扩展列表查询与更新。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = ConfigRepository(db)
        self.config = ConfigService(db)
        self.users = UserRepository(db)

    async def language_ratios(self) -> list[LanguageRatio]:
        snapshot = await load_sandbox_snapshot(self.config)
        return self._ratio_items(snapshot.languages)

    @staticmethod
    def _ratio_items(languages: dict[str, LanguageConfig]) -> list[LanguageRatio]:
        return [
            LanguageRatio(language=name, time_ratio=config.time_ratio, memory_ratio=config.memory_ratio)
            for name, config in sorted(languages.items())
        ]

    async def update_language_ratios(self, admin: User, changes: list[LanguageRatio]) -> list[LanguageRatio]:
        # 序列化同一 KV 行的并发更新，避免覆盖其他语言的变更。
        row = await self.repo.get_for_update(LANGUAGE_CONFIG_CATEGORY, LANGUAGE_CONFIG_KEY)
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "配置不存在：sandbox.languages", 404)
        languages = parse_language_configs(row.config_value)
        value = dict(row.config_value)
        seen: set[str] = set()
        now = utcnow()
        for item in changes:
            config = languages.get(item.language)
            if config is None or item.language in seen:
                raise APIError(PARAM_FORMAT_INVALID, "语言不存在或重复", 400)
            seen.add(item.language)
            if item.time_ratio == config.time_ratio and item.memory_ratio == config.memory_ratio:
                continue
            value[item.language] = {
                **value[item.language],
                "time_ratio": item.time_ratio,
                "memory_ratio": item.memory_ratio,
                "updated_at": now.isoformat(),
            }
        if value != row.config_value:
            row.config_value = value
            row.updated_by = admin.id
            row.updated_at = now
            await self.db.flush()
        # 即使是同值重试也重新同步 Redis；不改变原有更新人/更新时间。
        schedule_config_cache_sync(self.db, row.category)
        result = self._ratio_items(parse_language_configs(value))
        await commit_config_writes(self.db, self.repo.values_by_categories)
        return result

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
                if is_secret_config_key(r.config_key) and r.config_value
                else r.config_value,
                description=r.description,
                updated_by=updater_names.get(r.updated_by) if r.updated_by else None,
                updated_at=r.updated_at.isoformat(),
            )
            for r in rows
        ]

    async def update_configs(self, admin: User, items: list[ConfigUpdateItem]) -> list[ConfigItemOut]:
        rows = await self.repo.get_by_ids([item.id for item in items])
        by_id = {str(row.id): row for row in rows}
        for item in items:
            row = by_id.get(str(item.id))
            if row is None:
                raise APIError(RESOURCE_NOT_FOUND, f"配置不存在：{item.id}", 404)
            if (row.category, row.config_key) == (LANGUAGE_CONFIG_CATEGORY, LANGUAGE_CONFIG_KEY):
                raise APIError(PARAM_FORMAT_INVALID, "语言执行环境配置仅允许通过语言倍率接口修改", 400)
            value = item.config_value
            if row.category == LANGUAGE_CONFIG_CATEGORY:
                validate_sandbox_control(row.config_key, value)
            if row.category == "community" and row.config_key == COMMUNITY_FEATURE_SWITCHES_KEY:
                value = normalize_community_feature_switches(value)
            schedule_config_cache_sync(self.db, row.category)
            # 敏感键：提交掩码值视为「未修改」，避免把密文回写覆盖真实值
            if is_secret_config_key(row.config_key) and value == _PASSWORD_MASK:
                continue
            if json.dumps(value, sort_keys=True) == json.dumps(row.config_value, sort_keys=True):
                # 同值重试只同步缓存，不伪造配置修改时间/人。
                continue
            row.config_value = value
            # JSONB 中布尔值和数字不同，不能用 Python 的宽松相等规则略过修改。
            flag_modified(row, "config_value")
            row.updated_by = admin.id
        await self.db.flush()
        result = await self.list_configs(None)
        await commit_config_writes(self.db, self.repo.values_by_categories)
        return result
