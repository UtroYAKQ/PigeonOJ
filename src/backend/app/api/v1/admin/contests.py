"""admin 路由子域：contests。"""
from __future__ import annotations

import uuid

from fastapi import Depends, Query

from app.api.deps import (
    ContestServiceDep,
    get_current_admin,
)
from app.api.v1.admin import router
from app.enums import ContestStatus, ContestType
from app.models.user import User
from app.schemas.contest import AdminContestRegistration, ContestSummary
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/contests", response_model=ApiResponse[PaginatedResponse[ContestSummary]])
async def admin_list_contests(
    service: ContestServiceDep,
    _admin: User = Depends(get_current_admin),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: ContestStatus | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=128),
    contest_type: ContestType | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[ContestSummary]]:
    """比赛管理视图：admin 全量比赛（公开 + 团队，contest_type 过滤，含全部状态）。"""

    items, total = await service.list_manage(
        page=page, page_size=page_size, status=status, keyword=keyword,
        contest_type=contest_type,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get(
    "/contests/{contest_id}/registrations",
    response_model=ApiResponse[PaginatedResponse[AdminContestRegistration]],
)
async def admin_contest_registrations(
    contest_id: uuid.UUID,
    service: ContestServiceDep,
    _admin: User = Depends(get_current_admin),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
) -> ApiResponse[PaginatedResponse[AdminContestRegistration]]:
    """仅站点管理员可查看正式比赛当前有效的报名名单。"""
    items, total = await service.list_admin_registrations(
        contest_id, page=page, page_size=page_size, keyword=keyword,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))
