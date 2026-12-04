"""策略输出的列表过滤规格：仓储只执行，不自行推导可见性。"""
from __future__ import annotations

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class ProblemVisibilityFilter:
    """题目列表可见性：see_all 或 (公开 / 本人 / 所在组织) 的并集。"""

    viewer_id: uuid.UUID | None
    see_all: bool = False
    org_ids: frozenset[uuid.UUID] = frozenset()