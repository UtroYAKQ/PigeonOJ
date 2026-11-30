"""时间工具：全后端统一使用 UTC 时区感知时间（数据库列为 TIMESTAMPTZ）。"""
from __future__ import annotations

from datetime import UTC, datetime


def utcnow() -> datetime:
    """当前 UTC 时间（aware），用于时间戳写入与过期判定。"""
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    """把无时区的历史 / 外部 datetime 按 UTC 归一化；已带时区则原样返回。"""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
