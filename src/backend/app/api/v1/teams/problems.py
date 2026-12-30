"""teams 路由子域：problems。"""
from __future__ import annotations

import uuid

from fastapi import Depends, Query

from app.api.deps import (
    ProblemTeamCasesDep,
    get_current_user,
)
from app.api.v1.teams import router
from app.models.user import User
from app.schemas.judge import (
    SelfTestRequest,
    SelfTestResultOut,
    SubmissionCreatedResponse,
)
from app.schemas.problem import ProblemDetail, ProblemUpdate, TeamProblemSummary
from app.schemas.problem_set import (
    ProblemSetSubmissionCreate,
)
from app.schemas.team import (
    TeamProblemReferenceBatch,
    TeamProblemReferenceBatchResult,
    TeamProblemReferenceCreate,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get(
    "/{team_id}/problems", response_model=ApiResponse[PaginatedResponse[TeamProblemSummary]]
)
async def list_team_problems(
    team_id: uuid.UUID,
    problem_team: ProblemTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None),
    visibility: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamProblemSummary]]:
    """团队题库列表：成员见已发布（引用即授权，团队侧只读）；
    草稿 / 归档不在团队空间返回；支持 keyword / status 过滤。"""
    items, total = await problem_team.list_problems(
        user, team_id, keyword=keyword, status=status,
        page=page, page_size=page_size,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.post(
    "/{team_id}/problems/references", response_model=ApiResponse[TeamProblemSummary]
)
async def reference_team_problem(
    team_id: uuid.UUID,
    body: TeamProblemReferenceCreate,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamProblemSummary]:
    """引用题目进入团队题库（team_creator / team_admin）：来源 = 本组织组织题库
    ∪ 全站公开题，引用真实题（docs/contracts.md §6）。"""
    item = await problem_team.reference_problem(user, team_id, body)
    return ok(item)

@router.post(
    "/{team_id}/problems/references/batch",
    response_model=ApiResponse[TeamProblemReferenceBatchResult],
)
async def reference_team_problems_batch(
    team_id: uuid.UUID,
    body: TeamProblemReferenceBatch,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamProblemReferenceBatchResult]:
    """批量引用题目（team_creator / team_admin，一次 ≤50 题）：
    逐题校验、部分成功照常落库，失败项随响应返回。"""
    return ok(await problem_team.reference_problems(user, team_id, body))

@router.get(
    "/{team_id}/problems/arrangeable",
    response_model=ApiResponse[PaginatedResponse[TeamProblemSummary]],
)
async def search_team_arrangeable_problems(
    team_id: uuid.UUID,
    problem_team: ProblemTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    org_only: bool = Query(default=False),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamProblemSummary]]:
    """团队编排候选搜索（team_creator / team_admin）：已发布且
    （全站公开 ∪ 有权使用的所属组织题目 ∪ 合法历史团队引用）；团队题单编排挑题用。"""
    rows, total = await problem_team.list_arrangeable_problems(
        user, team_id, keyword=keyword, page=page, page_size=page_size, org_only=org_only
    )
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))

@router.get("/{team_id}/problems/arrangeable/{problem_id}", response_model=ApiResponse[ProblemDetail])
async def preview_team_arrangeable_problem(
    team_id: uuid.UUID, problem_id: uuid.UUID, problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user), contest_id: uuid.UUID | None = None,
) -> ApiResponse[ProblemDetail]:
    return ok(await problem_team.preview_arrangeable_problem(user, team_id, problem_id, contest_id=contest_id))


@router.get(
    "/{team_id}/problems/referenceable",
    response_model=ApiResponse[PaginatedResponse[TeamProblemSummary]],
)
async def search_team_referenceable_problems(
    team_id: uuid.UUID,
    problem_team: ProblemTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamProblemSummary]]:
    """团队题目引用候选搜索（team_creator / team_admin）：已发布 + 非团队题 +
    （本组织组织题 ∪ 全站公开）+ 未被该团队引用过（同团队同源仅一份快照）；引用页列表用。"""
    rows, total = await problem_team.list_referenceable_problems(
        user, team_id, keyword=keyword, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))

@router.put(
    "/{team_id}/problems/{problem_id}/statement",
    response_model=ApiResponse[TeamProblemSummary],
)
async def update_team_problem_statement(
    team_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ProblemUpdate,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamProblemSummary]:
    """团队题只读：旧题面编辑端点保留兼容，写入统一返回 2003。"""
    item = await problem_team.update_team_problem_statement(user, team_id, problem_id)
    return ok(item)

@router.get("/{team_id}/problems/{problem_id}", response_model=ApiResponse[ProblemDetail])
async def get_team_problem(
    team_id: uuid.UUID,
    problem_id: uuid.UUID,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemDetail]:
    """团队题库内题目详情（统一入口）：团队可见 + 归属校验后复用题库详情装配。"""
    return ok(await problem_team.get_problem_detail(user, team_id, problem_id))

@router.post(
    "/{team_id}/problems/{problem_id}/submissions",
    response_model=ApiResponse[SubmissionCreatedResponse],
)
async def create_team_problem_submission(
    team_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ProblemSetSubmissionCreate,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    """团队题库内交题（统一入口）：团队门控通过后走统一判题链路（submit_type='practice'）。"""
    return ok(
        await problem_team.create_problem_submission(
            user, team_id, problem_id, language=body.language, code=body.code
        )
    )

@router.post(
    "/{team_id}/problems/{problem_id}/run-code",
    response_model=ApiResponse[SelfTestResultOut],
)
async def run_team_problem_code(
    team_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: SelfTestRequest,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SelfTestResultOut]:
    """团队题库内用户自测：团队门控通过后豁免题库可见性，经网关派发一次性运行。"""
    return ok(await problem_team.run_problem_code(user, team_id, problem_id, body))
