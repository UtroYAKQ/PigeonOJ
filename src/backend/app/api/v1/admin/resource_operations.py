"""System-admin inventory reconciliation and explicitly confirmed single-key cleanup."""

from fastapi import Request, Response
from pydantic import BaseModel, Field, StrictBool

from app.api.deps import StorageInventoryDep
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.core.storage_keys import managed_blob_kind_and_base
from app.models.user import User
from app.utils.response import ApiResponse, ok


class ReconcileResult(BaseModel):
    processed: int
    complete: bool


@router.post("/resources/reconcile", response_model=ApiResponse[ReconcileResult])
async def reconcile_resources(service: StorageInventoryDep, response: Response, admin: User = _admin):
    response.headers["Cache-Control"] = "private, no-store"
    return ok(await service.reconcile())


class CleanupInput(BaseModel):
    object_key: str = Field(min_length=1, max_length=512)
    confirm: StrictBool
    retry: StrictBool = False


class CleanupResult(BaseModel):
    removed: bool


@router.post("/resources/cleanup", response_model=ApiResponse[CleanupResult])
async def cleanup_resource(
    body: CleanupInput,
    service: StorageInventoryDep,
    response: Response,
    request: Request,
    admin: User = _admin,
):
    response.headers["Cache-Control"] = "private, no-store"
    kind, base = managed_blob_kind_and_base(body.object_key)
    if kind in {"private", "inbox"} and base == body.object_key:
        # Record only the canonical object identifier, not request bodies.
        request.state.resource_cleanup_audit = {"object_key": base, "retry": body.retry}
    return ok(
        await service.cleanup(
            body.object_key,
            body.confirm,
            body.retry,
            actor_id=admin.id,
            request_id=getattr(request.state, "request_id", None),
        )
    )
