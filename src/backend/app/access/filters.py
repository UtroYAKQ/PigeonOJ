"""策略输出的列表过滤规格：仓储只执行，不自行推导可见性。"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ProblemVisibilityFilter:
    """题目列表可见性：see_all 或 (公开 / 本人 / 所在组织) 的并集。"""

    viewer_id: uuid.UUID | None
    see_all: bool = False
    org_ids: frozenset[uuid.UUID] = frozenset()

@dataclass(frozen=True)
class PracticeEligibilityFilter:
    """Authenticated personal-practice eligibility at one server request time."""

    visibility: ProblemVisibilityFilter
    now: datetime


@dataclass(frozen=True)
class PracticeCandidate:
    """Already eligible SQL candidate; direct answers whether naked problem permission suffices."""

    problem_id: uuid.UUID
    org_id: uuid.UUID | None
    direct: bool


@dataclass(frozen=True)
class ManagementSubmissionFilter:
    """The same code author restriction drives list capabilities and detail SQL."""

    include_restricted: bool
    code_author_id: uuid.UUID | None

    def can_view_code(self, author_id: uuid.UUID) -> bool:
        return self.code_author_id is None or self.code_author_id == author_id
