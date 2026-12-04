"""teams 路由子域：applications。"""
from __future__ import annotations

import uuid

from fastapi import Depends, Query

from app.api.deps import (
    TeamServiceDep,
    get_current_user,
)
from app.api.v1.teams import router
from app.models.user import User
from app.schemas.team import (
    TeamApplicationOut,
    TeamApplicationReview,
    TeamApplicationSubmit,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.post("/{team_id}/applications", response_model=ApiResponse[None])
async def submit_application(
    team_id: uuid.UUID,
    body: TeamApplicationSubmit,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """提交加入申请（已入队或已有 pending 申请返回 3003；邀请链接经校验记录来源）。"""
    await service.submit_application(user, team_id, body)
    return ok(None)

@router.get(
    "/{team_id}/applications", response_model=ApiResponse[PaginatedResponse[TeamApplicationOut]]
)
async def list_applications(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamApplicationOut]]:
    """申请列表（team_creator / team_admin；status 缺省 = pending）。"""
    items, total = await service.list_applications(user, team_id, status, page, page_size)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.post("/{team_id}/applications/{application_id}/review", response_model=ApiResponse[None])
async def review_application(
    team_id: uuid.UUID,
    application_id: uuid.UUID,
    body: TeamApplicationReview,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """审批加入申请（通过写在册成员 + team_member 授权；拒绝仅记录状态）。"""
    await service.review_application(user, team_id, application_id, body)
    return ok(None)
