"""题目域对象清理：失败回滚清理 + 事务提交后清理的统一入口。

旧对象清理统一走 app.core.object_cleanup（get_db 在 commit 成功后执行），
避免「对象已删、事务回滚」导致 DB 引用悬空。
"""
from __future__ import annotations

from app.core.object_cleanup import schedule_object_cleanup

__all__ = ["schedule_object_cleanup"]


async def _discard_uploaded(storage: object, keys: list[str]) -> None:
    """失败清理：尽力删除本次已上传的对象；删除失败仅忽略，不掩盖原异常。"""
    for key in keys:
        try:
            await storage.delete(key)
        except Exception:
            pass