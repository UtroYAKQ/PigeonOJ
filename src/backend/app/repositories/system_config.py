"""系统配置仓储。"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config_cache import SECRET_CONFIG_KEY_SUFFIX
from app.models.system_config import SystemConfig


class ConfigRepository:
    """system_configs 数据访问；admin 管理端点与业务读取共用。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get(self, category: str, key: str) -> SystemConfig | None:
        stmt = select(SystemConfig).where(
            SystemConfig.category == category, SystemConfig.config_key == key
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def get_for_update(self, category: str, key: str) -> SystemConfig | None:
        stmt = (
            select(SystemConfig)
            .where(SystemConfig.category == category, SystemConfig.config_key == key)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def values_by_categories(
        self, categories: list[str], *, include_secrets: bool = False,
    ) -> dict[str, dict[str, Any]]:
        # Read column values, not SQLAlchemy identity-mapped objects potentially
        # loaded before another writer committed. A multi-category read has one
        # PostgreSQL statement snapshot (used for registration security gates).
        stmt = select(SystemConfig.category, SystemConfig.config_key, SystemConfig.config_value).where(
            SystemConfig.category.in_(categories)
        )
        if not include_secrets:
            stmt = stmt.where(~SystemConfig.config_key.endswith(SECRET_CONFIG_KEY_SUFFIX))
        values: dict[str, dict[str, Any]] = {category: {} for category in categories}
        for category, key, value in await self.db.execute(stmt):
            values[category][key] = value
        return values

    async def values_by_category(self, category: str, *, include_secrets: bool = False) -> dict[str, Any]:
        return (await self.values_by_categories([category], include_secrets=include_secrets))[category]

    async def get_by_ids(self, config_ids: list[Any]) -> list[SystemConfig]:
        """按 id 批量取配置行（update_configs 批量选择，避免逐条 SELECT）。"""
        if not config_ids:
            return []
        stmt = select(SystemConfig).where(SystemConfig.id.in_(config_ids))
        return list((await self.db.execute(stmt)).scalars().all())

    async def list_by_category(self, category: str | None) -> list[SystemConfig]:
        stmt = select(SystemConfig)
        if category:
            stmt = stmt.where(SystemConfig.category == category)
        stmt = stmt.order_by(SystemConfig.category, SystemConfig.config_key)
        return list((await self.db.execute(stmt)).scalars().all())
