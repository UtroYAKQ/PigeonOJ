"""teams 路由子域：problem_sets。"""
from __future__ import annotations

import uuid

from fastapi import Depends, Query

from app.api.deps import (
    SetTeamCasesDep,
    get_current_user,
)
from app.api.v1.teams import router
from app.models.user import User
from app.schemas.judge import (
    SelfTestRequest,
    SelfTestResultOut,
    SubmissionCreatedResponse,
)
from app.schemas.problem import ProblemDetail
from app.schemas.problem_set import (
    ProblemSetDetail,
    ProblemSetItemsUpdate,
    ProblemSetSubmissionCreate,
    ProblemSetSummary,
)
from app.schemas.team import (
    TeamProblemSetCreate,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get(
    "/{team_id}/problem-sets", response_model=ApiResponse[PaginatedResponse[ProblemSetSummary]]
)
async def list_team_problem_sets(
    team_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[ProblemSetSummary]]:
    """团队题单列表：默认仅未下线；status 显式传入时按值过滤（团队管理视图）。"""
    items, total = await set_team.list_problem_sets(
        user, team_id, keyword=keyword, status=status, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.post("/{team_id}/problem-sets", response_model=ApiResponse[ProblemSetSummary])
async def create_team_problem_set(
    team_id: uuid.UUID,
    body: TeamProblemSetCreate,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetSummary]:
    """创建团队题单（team_creator / team_admin；team_id 由路径给定；团队题单恒 team_visible）。"""
    summary = await set_team.create_problem_set(user, team_id, body)
    return ok(summary)

@router.put("/{team_id}/problem-sets/{set_id}/items", response_model=ApiResponse[None])
async def replace_team_problem_set_items(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    body: ProblemSetItemsUpdate,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排团队题单（team_creator / team_admin）：候选 = 已发布且
    （本团队题目 ∪ 全站公开）；同一题单内不得重复。"""
    await set_team.replace_set_items(user, team_id, set_id, body.items)
    return ok(None)

@router.post("/{team_id}/problem-sets/{set_id}/archive", response_model=ApiResponse[ProblemSetSummary])
async def archive_team_problem_set(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetSummary]:
    """下线团队题单（team_creator / team_admin；不做物理删除）。"""
    summary = await set_team.archive_problem_set(user, team_id, set_id)
    return ok(summary)

@router.get(
    "/{team_id}/problem-sets/{set_id}", response_model=ApiResponse[ProblemSetDetail]
)
async def get_team_problem_set(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetDetail]:
    """团队题单详情（团队上下文统一入口）：成员门 + 归属校验后复用题单详情装配。"""
    return ok(await set_team.get_set_detail(user, team_id, set_id))

@router.get(
    "/{team_id}/problem-sets/{set_id}/problems/{problem_id}",
    response_model=ApiResponse[ProblemDetail],
)
async def get_team_set_problem(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    problem_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemDetail]:
    """团队题单内题目详情（团队上下文统一入口）：归属校验后复用题库详情装配。"""
    return ok(await set_team.get_set_problem_detail(user, team_id, set_id, problem_id))

@router.post(
    "/{team_id}/problem-sets/{set_id}/problems/{problem_id}/submissions",
    response_model=ApiResponse[SubmissionCreatedResponse],
)
async def create_team_set_submission(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ProblemSetSubmissionCreate,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    """团队题单内交题（团队上下文统一入口）：门控通过后走统一判题链路。"""
    return ok(
        await set_team.create_set_submission(
            user, team_id, set_id, problem_id, language=body.language, code=body.code
        )
    )

@router.post(
    "/{team_id}/problem-sets/{set_id}/problems/{problem_id}/run-code",
    response_model=ApiResponse[SelfTestResultOut],
)
async def run_team_set_problem_code(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: SelfTestRequest,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SelfTestResultOut]:
    """团队题单内用户自测：门控复用题目详情端点，豁免题库可见性后经网关派发。"""
    return ok(await set_team.run_set_problem_code(user, team_id, set_id, problem_id, body))
