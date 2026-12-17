"""社区路由（docs/contracts.md §11 端点，统一前缀 /api/v1）。

官方题解 / 用户题解 / 评论 / 举报；管理端点（/admin/solutions*、/admin/comments*）
注册在 admin 路由（与举报处理同层）。
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query

from app.api.deps import (
    CommunityServiceDep,
    get_current_user,
    get_optional_user,
)
from app.models.user import User
from app.schemas.community import (
    PlazaPostCreate,
    PlazaPostDetail,
    PlazaPostSummary,
    PlazaPostUpdate,
    CommentCreate,
    CommentOut,
    EditorialOut,
    ReportCreate,
    SolutionCreate,
    SolutionDetail,
    SolutionSummary,
    SolutionUpdate,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok

router = APIRouter(tags=["community"])


# ---- 官方题解 ----


@router.get(
    "/problems/{problem_id}/editorial", response_model=ApiResponse[EditorialOut]
)
async def get_editorial(
    problem_id: uuid.UUID,
    service: CommunityServiceDep,
    user: User | None = Depends(get_optional_user),
    contest_id: uuid.UUID | None = Query(default=None),
) -> ApiResponse[EditorialOut]:
    """官方题解（problems.solution 浏览视图）；带 contest_id 时执行比赛期题解门。"""
    return ok(await service.get_editorial(problem_id, user, contest_id))


# ---- 用户题解 ----


@router.get(
    "/problems/{problem_id}/solutions",
    response_model=ApiResponse[PaginatedResponse[SolutionSummary]],
)
async def list_solutions(
    problem_id: uuid.UUID,
    service: CommunityServiceDep,
    user: User | None = Depends(get_optional_user),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    mine: bool = Query(default=False),
    contest_id: uuid.UUID | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[SolutionSummary]]:
    """分享题解分页（published；mine=true 返回本人全部状态，需登录）；带 contest_id 时执行比赛期题解门。"""
    items, total = await service.list_solutions(
        problem_id, user, page, page_size, keyword, mine, contest_id
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.post(
    "/problems/{problem_id}/solutions",
    response_model=ApiResponse[SolutionDetail],
)
async def create_solution(
    problem_id: uuid.UUID,
    body: SolutionCreate,
    service: CommunityServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SolutionDetail]:
    detail = await service.create_solution(problem_id, user, body)
    return ok(detail)


@router.get("/solutions/{solution_id}", response_model=ApiResponse[SolutionDetail])
async def get_solution(
    solution_id: uuid.UUID,
    service: CommunityServiceDep,
    user: User | None = Depends(get_optional_user),
    contest_id: uuid.UUID | None = Query(default=None),
) -> ApiResponse[SolutionDetail]:
    return ok(await service.get_solution(solution_id, user, contest_id))


@router.put("/solutions/{solution_id}", response_model=ApiResponse[SolutionDetail])
async def update_solution(
    solution_id: uuid.UUID,
    body: SolutionUpdate,
    service: CommunityServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SolutionDetail]:
    detail = await service.update_solution(solution_id, user, body)
    return ok(detail)


@router.delete("/solutions/{solution_id}", response_model=ApiResponse[None])
async def remove_solution(
    solution_id: uuid.UUID,
    service: CommunityServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    await service.remove_solution(solution_id, user)
    return ok(None)


# ---- 评论 ----


@router.get(
    "/comments", response_model=ApiResponse[PaginatedResponse[CommentOut]]
)
async def list_comments(
    service: CommunityServiceDep,
    user: User | None = Depends(get_optional_user),
    target_type: str = Query(...),
    target_id: uuid.UUID = Query(...),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    parent_id: uuid.UUID | None = Query(default=None),
    include_deleted: bool = Query(default=False),
    focus_comment_id: uuid.UUID | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[CommentOut]]:
    """评论分页：一级评论（含回复预览）或 parent_id 指定回复页；include_deleted 仅 admin。"""
    items, total = await service.list_comments(
        target_type, target_id, user, page, page_size, parent_id, include_deleted, focus_comment_id
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.post("/comments", response_model=ApiResponse[CommentOut])
async def create_comment(
    body: CommentCreate,
    service: CommunityServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[CommentOut]:
    comment = await service.create_comment(user, body)
    return ok(comment)


@router.delete("/comments/{comment_id}", response_model=ApiResponse[None])
async def delete_comment(
    comment_id: uuid.UUID,
    service: CommunityServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    await service.delete_comment(comment_id, user)
    return ok(None)


# ---- 广场（广场内容） ----


@router.get("/plaza", response_model=ApiResponse[PaginatedResponse[PlazaPostSummary]])
async def list_plaza_posts(
    service: CommunityServiceDep,
    user: User | None = Depends(get_optional_user),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    mine: bool = Query(default=False),
) -> ApiResponse[PaginatedResponse[PlazaPostSummary]]:
    """广场内容分页（published；mine=true 返回本人全部状态，需登录）。"""
    items, total = await service.list_plaza_posts(user, page, page_size, keyword, mine)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.post("/plaza", response_model=ApiResponse[PlazaPostDetail])
async def create_plaza_post(
    body: PlazaPostCreate,
    service: CommunityServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[PlazaPostDetail]:
    detail = await service.create_plaza_post(user, body)
    return ok(detail)


@router.get("/plaza/{share_id}", response_model=ApiResponse[PlazaPostDetail])
async def get_plaza_post(
    share_id: uuid.UUID,
    service: CommunityServiceDep,
    user: User | None = Depends(get_optional_user),
) -> ApiResponse[PlazaPostDetail]:
    return ok(await service.get_plaza_post(share_id, user))


@router.put("/plaza/{share_id}", response_model=ApiResponse[PlazaPostDetail])
async def update_plaza_post(
    share_id: uuid.UUID,
    body: PlazaPostUpdate,
    service: CommunityServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[PlazaPostDetail]:
    detail = await service.update_plaza_post(share_id, user, body)
    return ok(detail)


@router.delete("/plaza/{share_id}", response_model=ApiResponse[None])
async def remove_plaza_post(
    share_id: uuid.UUID,
    service: CommunityServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    await service.remove_plaza_post(share_id, user)
    return ok(None)


# ---- 举报 ----


@router.post("/reports", response_model=ApiResponse[None])
async def create_report(
    body: ReportCreate,
    service: CommunityServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    await service.create_report(user, body)
    return ok(None)
