"""站点管理员只读查看虚拟比赛，不加入场次。"""
from uuid import UUID

from fastapi import Query

from app.api.deps import ContestServiceDep
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.enums import ContestStatus, ContestType, SubmissionStatus
from app.models.user import User
from app.schemas.contest import AdminVirtualDetail, AdminVirtualSummary, ContestSubmissionItem
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/virtual-sessions", response_model=ApiResponse[PaginatedResponse[AdminVirtualSummary]])
async def admin_virtual_sessions(
    service: ContestServiceDep, admin: User = _admin,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = Query(None, max_length=128),
    status: ContestStatus | None = None, contest_type: ContestType | None = None,
) -> ApiResponse[PaginatedResponse[AdminVirtualSummary]]:
    rows, total = await service.admin_virtual_sessions(page, page_size, keyword, status, contest_type)
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.get("/virtual-sessions/{sid}", response_model=ApiResponse[AdminVirtualDetail])
async def admin_virtual_detail(
    service: ContestServiceDep, sid: UUID, admin: User = _admin,
) -> ApiResponse[AdminVirtualDetail]:
    return ok(await service.admin_virtual_detail(sid))


@router.get("/virtual-sessions/{sid}/submissions",
            response_model=ApiResponse[PaginatedResponse[ContestSubmissionItem]])
async def admin_virtual_records(
    service: ContestServiceDep, sid: UUID, admin: User = _admin,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = Query(None, max_length=64),
    language: str | None = Query(None, max_length=32),
    status: SubmissionStatus | None = None, problem_id: UUID | None = None,
) -> ApiResponse[PaginatedResponse[ContestSubmissionItem]]:
    rows, total = await service.admin_virtual_records(sid, page, page_size, keyword, language, status, problem_id)
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))
