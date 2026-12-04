"""admin 路由子域：system（服务器状态采样快照，只读）。"""
from __future__ import annotations

from app.api.deps import (
    SystemStatusServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.schemas.admin import (
    SystemStatusOut,
)
from app.utils.response import ApiResponse, ok


@router.get("/system/status", response_model=ApiResponse[SystemStatusOut])
async def system_status(
    service: SystemStatusServiceDep,
    admin: User = _admin,
) -> ApiResponse[SystemStatusOut]:
    return ok(await service.snapshot())