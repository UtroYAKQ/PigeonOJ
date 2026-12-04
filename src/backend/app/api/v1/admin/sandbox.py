"""admin 路由子域：sandbox。"""
from __future__ import annotations

from app.api.deps import (
    SandboxServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.schemas.admin import (
    SandboxNodeOut,
)
from app.utils.response import ApiResponse, ok


@router.get("/sandbox/status", response_model=ApiResponse[list[SandboxNodeOut]])
async def sandbox_status(
    service: SandboxServiceDep,
    admin: User = _admin,
) -> ApiResponse[list[SandboxNodeOut]]:
    return ok(await service.status())
