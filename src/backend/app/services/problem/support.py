"""题目支撑：失败清理与通过率计数回写。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.problem import ProblemRepository

__all__ = ["bump_counters"]


async def bump_counters(
    db: AsyncSession, problem_id: uuid.UUID, *, accepted: bool
) -> None:
    """判题终态回写通过率计数（problem_counters upsert 原子累加，docs/contracts.md §10）。

    统计口径由调用方保证：verify 提交与 system_error 不进入本函数。
    SQL 细节见 ProblemRepository.bump_counters。
    """
    await ProblemRepository(db).bump_counters(problem_id, accepted=accepted)