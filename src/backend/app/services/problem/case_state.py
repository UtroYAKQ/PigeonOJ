"""测试点状态与判定集：纯规则 + 按集合读取测试点行。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import CaseStatus
from app.models.problem import Problem, TestCase
from app.repositories.test_case import TestCaseRepository

_CASE_FETCH_CONCURRENCY = 8


def _uuid_list(raw: list | None) -> list[uuid.UUID]:
    """JSONB id 引用列表 → UUID 列表（NULL / 空数组 → 空列表）。"""
    return [uuid.UUID(str(v)) for v in raw] if raw else []


def derive_case_status(problem: Problem) -> str:
    """case_status 缓存值：由两集合与已验标记推导（特判程序暂存改动同样算暂存）。"""
    has_pending = (
        problem.pending_case_ids is not None
        or getattr(problem, "pending_spj_oss_id", None) is not None
    )
    if not has_pending:
        return CaseStatus.OK if problem.active_case_ids else CaseStatus.EMPTY
    if getattr(problem, "pending_verified", False):
        return CaseStatus.VERIFIED
    return CaseStatus.TO_VERIFY if not problem.active_case_ids else CaseStatus.TO_REVERIFY


def staged_target(problem: Problem) -> tuple[list[uuid.UUID], bool]:
    """编辑视图目标状态：暂存集优先，否则生效集。返回 (ids, staged)。"""
    if problem.pending_case_ids is not None:
        return _uuid_list(problem.pending_case_ids), True
    return _uuid_list(problem.active_case_ids), False


def judged_case_ids(problem: Problem, *, verify: bool) -> list[uuid.UUID]:
    """判定集：验题提交按暂存集判（先试新点，NULL 退化生效集）；
    练习 / 比赛恒用生效集——未验证的暂存改动绝不影响正常判题。"""
    if verify and problem.pending_case_ids is not None:
        return _uuid_list(problem.pending_case_ids)
    return _uuid_list(problem.active_case_ids)


def judged_spj_key(problem: Problem, *, verify: bool = False) -> str | None:
    """判定集特判程序对象 key（docs/contracts.md §10.6）：

    验题提交按暂存判（暂存 '' = 移除 → None），练习 / 比赛恒用生效集。
    """
    if verify and problem.pending_spj_oss_id is not None:
        return problem.pending_spj_oss_id or None
    return problem.spj_oss_id or None


async def list_active_cases(db: AsyncSession, problem: Problem) -> list[TestCase]:
    """生效集行（判题唯一数据来源），按集合顺序。"""
    return await TestCaseRepository(db).list_by_ids(
        problem.id, _uuid_list(problem.active_case_ids)
    )


async def list_judged_cases(
    db: AsyncSession, problem: Problem, *, verify: bool = False
) -> list[TestCase]:
    """判定集行（verify=True 时为暂存集退化生效集，否则生效集）。"""
    return await TestCaseRepository(db).list_by_ids(
        problem.id, judged_case_ids(problem, verify=verify)
    )

def needs_reverification(problem: Problem) -> bool:
    """重验精确判定：存在暂存改动（测试点 / 特判程序），或样例晚于最近验题通过时间。"""
    if problem.verified_at is None:
        return True
    if problem.pending_case_ids is not None:
        return True
    if getattr(problem, "pending_spj_oss_id", None) is not None:
        return True
    return bool(
        problem.samples_updated_at and problem.samples_updated_at > problem.verified_at
    )