"""题目详情装配：ProblemDetailData → ProblemDetail 响应契约。"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import ProblemStatus, ProblemVisibility
from app.models.problem import Problem
from app.repositories.problem import ProblemRepository
from app.schemas.problem import ProblemDetail, SampleOut, TagPublic
from app.access import AccessDecision, AccessField, Action


@dataclass(frozen=True)
class ProblemDetailData:
    """题目详情装配结果：get_detail → 路由 _detail 的进程内传输结构。"""

    problem: Problem
    samples: list[SampleOut]
    tags: list[TagPublic]
    can_manage: bool
    needs_reverification: bool
    # 通过率计数（problem_counters，无记录按 0）
    submission_count: int = 0
    accepted_count: int = 0
    # 内容源（团队薄引用题 = 源题；其余情况与 problem 相同，None 视为同体）
    content: Problem | None = None
    # 本次判定的权限结果（字段裁剪 / 能力）
    decision: AccessDecision | None = None


def to_problem_detail(
    detail: ProblemDetailData, *, direct_editorial_only: bool = False,
) -> ProblemDetail:
    """题目详情装配：ProblemDetailData → 响应契约（测试点 / 题解仅管理角色可见）。

    题库路由（GET /problems/{id}）与题单路由（GET /problem-sets/{id}/problems/{pid}）共用，
    保证两个入口的详情结构与可见性门控完全一致（docs/contracts.md §8.2）。

    团队薄引用题：id / 可见性 / 发布事实 / 计数取壳行，题面、时限、难度、标签、
    case_status 等取 `content`（源题实时状态）；源题归档不影响团队题作答。
    """
    problem = detail.problem
    content = detail.content or problem
    # 团队的题库引用并不赋予裸路径读取题解权限。管理者与公开题仍可查看，
    # 其余仅依赖团队引用的成员不显示无法使用的源题解入口。
    can_view_editorial = not direct_editorial_only or detail.can_manage or (
        problem.status == ProblemStatus.PUBLISHED
        and problem.org_id is None
        and problem.visibility == ProblemVisibility.PUBLIC
    )
    return ProblemDetail(
        id=problem.id,
        title=content.title,
        allowed_languages=content.allowed_languages,
        pending_languages=content.pending_languages if detail.can_manage else None,
        has_sqlite_standard=content.sqlite_standards is not None,
        background=content.background,
        description=content.description,
        input_description=content.input_description,
        output_description=content.output_description,
        note=content.note,
        solution=content.solution if detail.can_manage else None,
        time_limit_ms=content.time_limit_ms,
        memory_limit_mb=content.memory_limit_mb,
        status=problem.status,
        visibility=problem.visibility,
        is_verified=problem.is_verified,
        verified_by=problem.verified_by,
        verified_at=problem.verified_at,
        owner_id=problem.owner_id,
        published_at=problem.published_at,
        created_at=problem.created_at,
        updated_at=content.updated_at,
        difficulty=content.difficulty,
        submission_count=detail.submission_count,
        accepted_count=detail.accepted_count,
        samples=detail.samples,
        tags=(
            []
            if detail.decision and detail.decision.hides(AccessField.TAGS)
            else detail.tags
        ),
        can_manage=detail.can_manage,
        can_view_editorial=(
            can_view_editorial
            and (detail.decision is None or detail.decision.entry_visible(Action.VIEW_EDITORIAL))
        ),
        needs_reverification=bool(detail.needs_reverification),
        case_status=content.case_status,
        samples_updated_at=content.samples_updated_at,
        has_spj=bool(content.spj_oss_id),
    )

async def get_problem(db: AsyncSession, problem_id: uuid.UUID) -> Problem:
    """跨模块题目取数入口：不存在抛 3001。"""
    problem = await ProblemRepository(db).get_by_id(problem_id)
    if problem is None:
        raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
    return problem