"""teams 路由子域：problem_sets。"""
from __future__ import annotations

import uuid

from fastapi import Depends, Query

from app.api.deps import (
    SetTeamCasesDep,
    get_current_user,
)
from app.api.v1.teams import router
from app.core.exceptions import APIError
from app.enums import SubmissionStatus
from app.models.user import User
from app.schemas.judge import (
    SelfTestRequest,
    SelfTestResultOut,
    SubmissionCreatedResponse,
    SubmissionDetailOut,
)
from app.schemas.problem import ProblemDetail
from app.schemas.problem_set import (
    ProblemSetDetail,
    ProblemSetItemAdd,
    ProblemSetItemMove,
    ProblemSetItemsArrange,
    ProblemSetItemsUpdate,
    ProblemSetSubmissionCreate,
    ProblemSetSummary,
    TeamSetBoardOut,
    TeamSetSubmissionItem,
)
from app.schemas.team import (
    TeamProblemSetCreate,
    TeamProblemSetImport,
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

@router.post("/{team_id}/problem-sets/import", response_model=ApiResponse[ProblemSetSummary])
async def import_org_problem_set(
    team_id: uuid.UUID,
    body: TeamProblemSetImport,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetSummary]:
    """从组织预设题单一键导入团队题单（团队管理者 + 来源组织管理员；仅同组织）。"""
    return ok(await set_team.import_org_set(user, team_id, body))


@router.put("/{team_id}/problem-sets/{set_id}/items", response_model=ApiResponse[None])
async def replace_team_problem_set_items(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    body: ProblemSetItemsUpdate,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排团队题单（team_creator / team_admin）：候选 = 已发布且
    （全站公开 ∪ 有权使用的所属组织题目 ∪ 合法历史团队引用）；同一题单内不得重复。"""
    await set_team.replace_set_items(user, team_id, set_id, body.items)
    return ok(None)


@router.put(
    "/{team_id}/problem-sets/{set_id}/items/batch",
    response_model=ApiResponse[None],
)
async def arrange_team_problem_set_items(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    body: ProblemSetItemsArrange,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排团队题单：按页整页批量提交（删除 / 本页重排 / 末尾追加，统一保存）。"""
    await set_team.arrange_set_page(user, team_id, set_id, body)
    return ok(None)


@router.post(
    "/{team_id}/problem-sets/{set_id}/items", response_model=ApiResponse[None]
)
async def add_team_problem_set_item(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    body: ProblemSetItemAdd,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排团队题单：向末尾添加单题（增量，团队管理者）。"""
    await set_team.add_set_item(user, team_id, set_id, body.problem_id)
    return ok(None)


@router.delete(
    "/{team_id}/problem-sets/{set_id}/items/{problem_id}",
    response_model=ApiResponse[None],
)
async def remove_team_problem_set_item(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    problem_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排团队题单：移除单题（增量，团队管理者）。"""
    await set_team.remove_set_item(user, team_id, set_id, problem_id)
    return ok(None)


@router.put(
    "/{team_id}/problem-sets/{set_id}/items/{problem_id}/position",
    response_model=ApiResponse[None],
)
async def move_team_problem_set_item(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ProblemSetItemMove,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排团队题单：移动单题到指定位置（增量，团队管理者）。"""
    await set_team.move_set_item(
        user, team_id, set_id, problem_id, body.position
    )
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
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetDetail]:
    """团队题单详情（团队上下文统一入口）：成员门 + 归属校验后复用题单详情装配（题目分页）。"""
    return ok(
        await set_team.get_set_detail(
            user, team_id, set_id, page=page, page_size=page_size
        )
    )

@router.get(
    "/{team_id}/problem-sets/{set_id}/board",
    response_model=ApiResponse[TeamSetBoardOut],
)
async def get_team_problem_set_board(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamSetBoardOut]:
    """团队题单排行榜：团队成员可见（成员按总分排行 + 各题最高分，分页）。"""
    return ok(
        await set_team.get_set_board(
            user, team_id, set_id, page=page, page_size=page_size
        )
    )

@router.get(
    "/{team_id}/problem-sets/{set_id}/submissions",
    response_model=ApiResponse[PaginatedResponse[TeamSetSubmissionItem]],
)
async def list_team_problem_set_submissions(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    language: str | None = Query(default=None, max_length=32),
    status: str | None = Query(default=None),
    problem_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamSetSubmissionItem]]:
    """团队题单提交记录：仅团队管理者可见（题单题目 × 在册成员 × 练习提交）。"""
    try:
        status_value = SubmissionStatus(status) if status else None
    except ValueError as exc:
        raise APIError.bad_query(exc) from exc
    items, total = await set_team.list_set_submissions(
        user,
        team_id,
        set_id,
        status=status_value,
        language=language,
        problem_id=problem_id,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get(
    "/{team_id}/problem-sets/{set_id}/submissions/{submission_id}",
    response_model=ApiResponse[SubmissionDetailOut],
)
async def get_team_problem_set_submission(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    submission_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionDetailOut]:
    """团队题单提交详情：仅团队管理者可见（含代码与逐测试点结果）。"""
    return ok(
        await set_team.get_set_submission_detail(
            user, team_id, set_id, submission_id
        )
    )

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
