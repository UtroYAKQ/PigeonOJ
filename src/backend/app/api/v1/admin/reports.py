"""admin 路由子域：reports。"""
from __future__ import annotations

import uuid

from fastapi import Query

from app.api.deps import (
    ReportServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.schemas.admin import (
    ReportHandleRequest,
    ReportOut,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/reports", response_model=ApiResponse[PaginatedResponse[ReportOut]])
async def list_reports(
    service: ReportServiceDep,
    admin: User = _admin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
) -> ApiResponse[PaginatedResponse[ReportOut]]:
    items, total = await service.list(page, page_size, status)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get("/reports/{report_id}", response_model=ApiResponse[ReportOut])
async def get_report(
    report_id: uuid.UUID,
    service: ReportServiceDep,
    admin: User = _admin,
) -> ApiResponse[ReportOut]:
    """单条举报详情（举报详情页按 id 直接打开，无需先经列表）。"""
    return ok(await service.get(report_id))

@router.post("/reports/{report_id}/handle", response_model=ApiResponse[None])
async def handle_report(
    report_id: uuid.UUID,
    body: ReportHandleRequest,
    service: ReportServiceDep,
    admin: User = _admin,
) -> ApiResponse[None]:
    await service.handle(report_id, admin, body.action)
    return ok(None)
