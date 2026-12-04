"""admin 路由子域：tags。"""
from __future__ import annotations

import uuid

from fastapi import Query

from app.api.deps import (
    TagServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.schemas.problem import (
    TagCreate,
    TagOut,
    TagUpdate,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/tags", response_model=ApiResponse[PaginatedResponse[TagOut]])
async def list_tags(
    service: TagServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    admin: User = _admin,
) -> ApiResponse[PaginatedResponse[TagOut]]:
    """标签管理分页列表（含已归档；激活在前、归档在后；keyword 模糊匹配标签名）。"""
    rows, total = await service.list_all_page(keyword, page, page_size)
    return ok(
        PaginatedResponse(
            items=[TagOut.model_validate(row) for row in rows],
            total=total, page=page, page_size=page_size,
        )
    )

@router.post("/tags", response_model=ApiResponse[TagOut])
async def create_tag(
    body: TagCreate,
    service: TagServiceDep,
    admin: User = _admin,
) -> ApiResponse[TagOut]:
    tag = await service.create(body)
    return ok(TagOut.model_validate(tag))

@router.put("/tags/{tag_id}", response_model=ApiResponse[TagOut])
async def update_tag(
    tag_id: uuid.UUID,
    body: TagUpdate,
    service: TagServiceDep,
    admin: User = _admin,
) -> ApiResponse[TagOut]:
    tag = await service.update(tag_id, body)
    return ok(TagOut.model_validate(tag))

@router.post("/tags/{tag_id}/archive", response_model=ApiResponse[TagOut])
async def archive_tag(
    tag_id: uuid.UUID,
    service: TagServiceDep,
    admin: User = _admin,
) -> ApiResponse[TagOut]:
    tag = await service.archive(tag_id)
    return ok(TagOut.model_validate(tag))
