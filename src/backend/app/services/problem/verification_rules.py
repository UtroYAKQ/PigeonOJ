from __future__ import annotations

from app.models.problem import Problem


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
