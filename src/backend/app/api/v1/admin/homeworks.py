"""全站作业管理，仅站点管理员可访问。"""
from typing import Literal
from uuid import UUID

from fastapi import Query

from app.api.deps import HomeworkCasesDep
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.schemas.homework import AdminHomeworkDetail, AdminHomeworkRow, AdminHomeworkUpdate, HomeworkStanding
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/homeworks", response_model=ApiResponse[PaginatedResponse[AdminHomeworkRow]])
async def admin_list_homeworks(
    service: HomeworkCasesDep, admin: User = _admin,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = Query(None, max_length=128),
    status: Literal["scheduled", "running", "closed"] | None = None,
    allow_late: bool | None = None,
) -> ApiResponse[PaginatedResponse[AdminHomeworkRow]]:
    rows, total = await service.admin_page(
        page=page, page_size=page_size, keyword=keyword, status=status, allow_late=allow_late,
    )
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.get("/homeworks/{homework_id}", response_model=ApiResponse[AdminHomeworkDetail])
async def admin_get_homework(
    service: HomeworkCasesDep, homework_id: UUID, admin: User = _admin,
) -> ApiResponse[AdminHomeworkDetail]:
    return ok(await service.admin_detail(homework_id))


@router.get("/homeworks/{homework_id}/members", response_model=ApiResponse[PaginatedResponse[HomeworkStanding]])
async def admin_homework_members(
    service: HomeworkCasesDep, homework_id: UUID, admin: User = _admin,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = Query(None, max_length=64),
) -> ApiResponse[PaginatedResponse[HomeworkStanding]]:
    rows, total = await service.admin_members(homework_id, page, page_size, keyword)
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.patch("/homeworks/{homework_id}", response_model=ApiResponse[None])
async def admin_update_homework(
    service: HomeworkCasesDep, homework_id: UUID, body: AdminHomeworkUpdate, admin: User = _admin,
) -> ApiResponse[None]:
    await service.admin_update(homework_id, body)
    return ok(None)
