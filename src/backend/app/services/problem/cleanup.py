"""MinIO 对象清理：事务后延迟清理与失败回滚清理。"""
from __future__ import annotations

import asyncio
import logging

from app.core.storage import get_storage

logger = logging.getLogger(__name__)
_cleanup_tasks: set[asyncio.Task] = set()


def schedule_object_cleanup(stale_keys: list[str]) -> None:
    """事务提交后异步清理 MinIO 旧对象（fire-and-forget，docs/contracts.md §7）。"""
    if not stale_keys:
        return

    async def _cleanup(keys: list[str]) -> None:
        storage = get_storage()
        for key in keys:
            try:
                await storage.delete(key)
            except Exception:
                logger.exception("MinIO object cleanup failed: key=%s", key)

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(_cleanup(stale_keys))
    _cleanup_tasks.add(task)
    task.add_done_callback(_cleanup_tasks.discard)


async def _discard_uploaded(storage: object, keys: list[str]) -> None:
    """失败清理：尽力删除本次已上传的对象；删除失败仅忽略，不掩盖原异常。"""
    for key in keys:
        try:
            await storage.delete(key)
        except Exception:
            pass