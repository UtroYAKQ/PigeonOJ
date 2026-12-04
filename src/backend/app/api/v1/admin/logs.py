"""admin 路由子域：logs。"""
from __future__ import annotations

from fastapi import Query

from app.api.deps import (
    LogServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import LogPage, _admin
from app.models.user import User
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/logs/{log_type}", response_model=ApiResponse[LogPage])
async def list_logs(
    log_type: str,
    service: LogServiceDep,
    admin: User = _admin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = None,
    nickname: str | None = None,
    start: str | None = None,
    end: str | None = None,
) -> ApiResponse[LogPage]:
    items, total = await service.list(log_type, page, page_size, keyword, nickname, start, end)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.delete("/logs/{log_type}", response_model=ApiResponse[None])
async def clear_logs(
    log_type: str,
    service: LogServiceDep,
    admin: User = _admin,
) -> ApiResponse[None]:
    """一键清空指定类型日志（admin 危险操作；清的是全表，不做时间过滤）。"""
    await service.clear(log_type)
    return ok(None)
