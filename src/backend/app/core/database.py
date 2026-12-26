"""异步数据库：引擎 / 会话工厂 / 依赖注入（SQLAlchemy 2.0 + asyncpg）。

连接串来自环境变量 DATABASE_URL（见 app/config.py 与 docs/operations.md）。
"""
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.storage_catalog_io import storage_transaction
from app.settings.config import get_settings


class Base(DeclarativeBase):
    """所有 ORM 模型的基类；表结构唯一来源是 alembic/versions/ 下的迁移。"""


settings = get_settings()

engine = create_async_engine(
    settings.database_url,
    pool_pre_ping=True,
    hide_parameters=True,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
)

SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """请求级事务：引用随业务写入一起提交或回滚，不在请求结束时删除对象。"""
    async with SessionLocal() as session:
        try:
            with storage_transaction(session):
                yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
