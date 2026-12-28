from uuid import UUID

from fastapi import Body

from app.api.deps import DeletionServiceDep, DeletionKind
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.utils.response import ApiResponse, ok


@router.post("/deletion/{kind}/eligible", response_model=ApiResponse[list[UUID]])
async def eligible_for_deletion(
    kind: DeletionKind,
    service: DeletionServiceDep,
    ids: list[UUID] = Body(max_length=200),
    admin: User = _admin,
):
    return ok(await service.eligible(kind, ids))


@router.delete("/deletion/{kind}/{item_id}", response_model=ApiResponse[None])
async def delete_managed_item(
    kind: DeletionKind,
    item_id: UUID,
    service: DeletionServiceDep,
    admin: User = _admin,
):
    await service.remove(kind, item_id)
    return ok(None)
