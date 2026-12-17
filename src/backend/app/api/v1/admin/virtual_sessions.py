"""Platform admin virtual sessions: list and inspect without mutating the session."""
from uuid import UUID

from fastapi import Query

from app.api.deps import AdminVirtualSessionServiceDep
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.enums import ContestStatus, ContestType
from app.models.user import User
from app.schemas.admin import AdminVirtualSessionDetail, AdminVirtualSessionItem
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/virtual-sessions", response_model=ApiResponse[PaginatedResponse[AdminVirtualSessionItem]])
async def admin_list_virtual_sessions(
    service: AdminVirtualSessionServiceDep,
    admin: User = _admin,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    title: str | None = Query(default=None, max_length=128),
    team: str | None = Query(default=None, max_length=64),
    creator: str | None = Query(default=None, max_length=64),
    source: ContestType | None = Query(default=None),
    status: ContestStatus | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[AdminVirtualSessionItem]]:
    items, total = await service.list_sessions(
        page=page, page_size=page_size, title=title, team=team, creator=creator,
        source=source, status=status,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get("/virtual-sessions/{session_id}", response_model=ApiResponse[AdminVirtualSessionDetail])
async def admin_get_virtual_session(
    session_id: UUID,
    service: AdminVirtualSessionServiceDep,
    admin: User = _admin,
) -> ApiResponse[AdminVirtualSessionDetail]:
    return ok(await service.get_session(session_id))
