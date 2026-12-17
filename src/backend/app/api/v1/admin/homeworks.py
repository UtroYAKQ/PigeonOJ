"""全站作业管理：只读列表、进度、统计导出。"""
from typing import Literal
from uuid import UUID

from fastapi import Query
from fastapi.responses import StreamingResponse

from app.api.deps import AdminHomeworkServiceDep
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.schemas.admin_homework import (
    AdminHomeworkDetail, AdminHomeworkStudent, AdminHomeworkSummary, HomeworkStatus,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/homeworks", response_model=ApiResponse[PaginatedResponse[AdminHomeworkSummary]])
async def admin_homeworks(service: AdminHomeworkServiceDep, admin: User = _admin,
                          page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                          keyword: str | None = Query(None, max_length=128),
                          team_id: UUID | None = None, status: HomeworkStatus | None = None):
    items, total = await service.list(page, page_size, keyword, team_id, status)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get("/homeworks/{hid}", response_model=ApiResponse[AdminHomeworkDetail])
async def admin_homework(hid: UUID, service: AdminHomeworkServiceDep, admin: User = _admin):
    return ok(await service.detail(hid))


@router.get("/homeworks/{hid}/progress", response_model=ApiResponse[PaginatedResponse[AdminHomeworkStudent]])
async def admin_homework_progress(hid: UUID, service: AdminHomeworkServiceDep, admin: User = _admin,
                                  page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    items, total = await service.progress(hid, page, page_size)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get("/homeworks/{hid}/progress.csv", response_class=StreamingResponse,
            responses={200: {"content": {"text/csv": {}}}})
async def admin_homework_csv(hid: UUID, service: AdminHomeworkServiceDep, admin: User = _admin,
                             lang: Literal["zh", "en"] = "zh"):
    return StreamingResponse(await service.export(hid, lang), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="homework-{hid}.csv"',
                                      "Cache-Control": "private, no-store"})
