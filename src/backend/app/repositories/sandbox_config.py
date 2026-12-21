"""沙箱语言配置仓储。"""
from __future__ import annotations
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.judge import SandboxConfig

class SandboxConfigRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_languages(self) -> list[SandboxConfig]:
        return list(await self.db.scalars(select(SandboxConfig).order_by(SandboxConfig.language)))

    async def get_by_language(self, language: str) -> SandboxConfig | None:
        return await self.db.scalar(
            select(SandboxConfig).where(SandboxConfig.language == language)
        )
