"""题目支撑：失败清理与通过率计数回写。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.object_cleanup import schedule_object_cleanup
from app.repositories.problem import ProblemRepository

__all__ = ["schedule_object_cleanup", "_discard_uploaded", "bump_counters"]


async def _discard_uploaded(storage: object, keys: list[str]) -> None:
    """失败清理：尽力删除本次已上传的对象；删除失败仅忽略，不掩盖原异常。"""
    for key in keys:
        try:
            await storage.delete(key)
        except Exception:
            pass


async def bump_counters(
    db: AsyncSession, problem_id: uuid.UUID, *, accepted: bool
) -> None:
    """判题终态回写通过率计数（problem_counters upsert 原子累加，docs/contracts.md §10）。

    统计口径由调用方保证：verify 提交与 system_error 不进入本函数。
    SQL 细节见 ProblemRepository.bump_counters。
    """
    await ProblemRepository(db).bump_counters(problem_id, accepted=accepted)