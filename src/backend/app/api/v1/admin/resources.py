"""System-admin read-only storage inventory and permission-checked preview."""
from __future__ import annotations

from fastapi import Query, Response

from app.api.deps import SessionDep, ProblemServiceDep
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.schemas.resource import (
    ResourceKind, ResourcePage, ResourceStatus, ResourcePreview,
)
from app.services.admin.resources import list_resources, preview_judge_resource
from app.utils.response import ApiResponse, ok


@router.get("/resources", response_model=ApiResponse[ResourcePage])
async def resources(
    db: SessionDep,
    response: Response,
    admin: User = _admin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = Query(None, max_length=512),
    kind: ResourceKind | None = None,
    status: ResourceStatus | None = None,
    refresh: bool = False,
) -> ApiResponse[ResourcePage]:
    response.headers["Cache-Control"] = "private, no-store"
    return ok(await list_resources(
        db, page=page, page_size=page_size, keyword=keyword,
        kind=kind, status=status, refresh=refresh,
    ))



@router.get("/resources/preview", response_model=ApiResponse[ResourcePreview])
async def resource_preview(
    db: SessionDep, problems: ProblemServiceDep, response: Response, admin: User = _admin,
    object_key: str = Query(..., max_length=512),
) -> ApiResponse[ResourcePreview]:
    response.headers["Cache-Control"] = "private, no-store"
    return ok(await preview_judge_resource(db, problems, admin, object_key))
