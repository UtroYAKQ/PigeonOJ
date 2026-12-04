"""admin 路由子域：contests。"""
from __future__ import annotations

from fastapi import Depends, Query

from app.api.deps import (
    ContestServiceDep,
    get_current_user,
)
from app.api.v1.admin import router
from app.enums import ContestStatus, ContestType
from app.models.user import User
from app.schemas.contest import ContestSummary
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/contests", response_model=ApiResponse[PaginatedResponse[ContestSummary]])
async def admin_list_contests(
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: ContestStatus | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=128),
    contest_type: ContestType | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[ContestSummary]]:
    """比赛管理视图：admin 全量比赛（公开 + 团队，contest_type 过滤）、
    其余管理角色仅本人创建（含全部状态）。"""
    await service.require_site_admin(user)
    items, total = await service.list_manage(
        user=user, page=page, page_size=page_size, status=status, keyword=keyword,
        contest_type=contest_type,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))
