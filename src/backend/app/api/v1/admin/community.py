"""admin 路由子域：community。"""
from __future__ import annotations

import uuid

from fastapi import Query

from app.api.deps import (
    CommunityServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.schemas.community import (
    AdminCodeShareDetailOut,
    AdminCodeShareOut,
    AdminCodeShareStatusUpdate,
    AdminCommentStatusUpdate,
    AdminSolutionDetailOut,
    AdminSolutionOut,
    AdminSolutionStatusUpdate,
    CommentAdminOut,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get(
    "/solutions", response_model=ApiResponse[PaginatedResponse[AdminSolutionOut]]
)
async def admin_list_solutions(
    service: CommunityServiceDep,
    admin: User = _admin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    keyword: str | None = Query(default=None, max_length=128),
    problem_id: uuid.UUID | None = None,
) -> ApiResponse[PaginatedResponse[AdminSolutionOut]]:
    """题解管理列表（全状态；评论治理经行内预览下钻，不设独立评论列表页）。"""
    items, total = await service.admin_list_solutions(page, page_size, status, keyword, problem_id)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get("/solutions/{solution_id}", response_model=ApiResponse[AdminSolutionDetailOut])
async def admin_get_solution(
    solution_id: uuid.UUID,
    service: CommunityServiceDep,
    admin: User = _admin,
) -> ApiResponse[AdminSolutionDetailOut]:
    """题解管理详情（含正文；管理台与举报详情页按 id 直接打开）。"""
    return ok(await service.admin_get_solution(solution_id))

@router.put("/solutions/{solution_id}/status", response_model=ApiResponse[None])
async def admin_set_solution_status(
    solution_id: uuid.UUID,
    body: AdminSolutionStatusUpdate,
    service: CommunityServiceDep,
    admin: User = _admin,
) -> ApiResponse[None]:
    await service.admin_set_solution_status(solution_id, body.status)
    return ok(None)

@router.get("/comments/{comment_id}", response_model=ApiResponse[CommentAdminOut])
async def admin_get_comment(
    comment_id: uuid.UUID,
    service: CommunityServiceDep,
    admin: User = _admin,
) -> ApiResponse[CommentAdminOut]:
    """评论管理上下文（举报处理页定位所属题解；community.md）。"""
    return ok(await service.admin_get_comment(comment_id))

@router.put("/comments/{comment_id}/status", response_model=ApiResponse[None])
async def admin_set_comment_status(
    comment_id: uuid.UUID,
    body: AdminCommentStatusUpdate,
    service: CommunityServiceDep,
    admin: User = _admin,
) -> ApiResponse[None]:
    await service.admin_set_comment_status(comment_id, body.is_deleted)
    return ok(None)

@router.get("/codes", response_model=ApiResponse[PaginatedResponse[AdminCodeShareOut]])
async def admin_list_code_shares(
    service: CommunityServiceDep,
    admin: User = _admin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    keyword: str | None = Query(default=None, max_length=128),
    language: str | None = Query(default=None, max_length=32),
) -> ApiResponse[PaginatedResponse[AdminCodeShareOut]]:
    """代码分享管理列表（全状态；预览复用 GET /codes/{id}）。"""
    items, total = await service.admin_list_code_shares(page, page_size, status, keyword, language)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get("/codes/{share_id}", response_model=ApiResponse[AdminCodeShareDetailOut])
async def admin_get_code_share(
    share_id: uuid.UUID,
    service: CommunityServiceDep,
    admin: User = _admin,
) -> ApiResponse[AdminCodeShareDetailOut]:
    """代码分享管理详情（含说明与代码；管理台与举报详情页按 id 直接打开）。"""
    return ok(await service.admin_get_code_share(share_id))

@router.put("/codes/{share_id}/status", response_model=ApiResponse[None])
async def admin_set_code_share_status(
    share_id: uuid.UUID,
    body: AdminCodeShareStatusUpdate,
    service: CommunityServiceDep,
    admin: User = _admin,
) -> ApiResponse[None]:
    await service.admin_set_code_share_status(share_id, body.status)
    return ok(None)
