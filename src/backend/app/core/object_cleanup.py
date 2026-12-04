"""请求级对象清理：业务事务内登记，commit 成功后再删除 MinIO 旧对象。

背景（docs/architecture.md §5.7）：头像 / SPJ / 测试点替换会失效旧对象。
若在事务提交前删除，commit 失败回滚后 DB 仍引用旧 key，对象却已消失；
因此业务只登记 key，由 get_db 在 commit 成功后统一执行。
"""
from __future__ import annotations

import logging
from contextvars import ContextVar

logger = logging.getLogger(__name__)

_pending: ContextVar[list[str] | None] = ContextVar("pending_object_cleanup", default=None)


def begin_object_cleanup() -> None:
    """请求级事务开始：初始化待删集合（get_db 调用）。"""
    _pending.set([])


def schedule_object_cleanup(stale_keys: list[str]) -> None:
    """登记事务提交后要删除的对象 key（回滚时由 discard 丢弃）。"""
    if not stale_keys:
        return
    bucket = _pending.get()
    if bucket is None:
        bucket = []
        _pending.set(bucket)
    for key in stale_keys:
        if key and key not in bucket:
            bucket.append(key)


def discard_object_cleanup() -> None:
    """事务回滚：丢弃待删集合，保留仍被 DB 引用的对象。"""
    _pending.set(None)


async def flush_object_cleanup() -> None:
    """事务提交成功：执行对象删除（失败只记日志，不影响请求结果）。"""
    keys = _pending.get()
    _pending.set(None)
    if not keys:
        return
    try:
        from app.core.storage import get_storage

        storage = get_storage()
    except Exception:
        logger.exception("对象存储未配置，跳过 %d 个旧对象清理", len(keys))
        return
    for key in keys:
        try:
            await storage.delete(key)
        except Exception:
            logger.exception("MinIO object cleanup failed: key=%s", key)