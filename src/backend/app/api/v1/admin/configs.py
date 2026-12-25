"""admin 路由子域：configs。"""
from __future__ import annotations

from app.api.deps import (
    AdminConfigServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.schemas.admin import (
    ConfigItemOut,
    ConfigUpdateRequest,
    LanguageRatio,
    LanguageRatiosUpdate,
)
from app.utils.response import ApiResponse, ok


@router.get("/configs/language-ratios")
async def list_language_ratios(
    service: AdminConfigServiceDep, admin: User = _admin,
) -> ApiResponse[list[LanguageRatio]]:
    return ok(await service.language_ratios())


@router.put("/configs/language-ratios")
async def update_language_ratios(
    body: LanguageRatiosUpdate, service: AdminConfigServiceDep, admin: User = _admin,
) -> ApiResponse[list[LanguageRatio]]:
    return ok(await service.update_language_ratios(admin, body.items))


@router.get("/configs", response_model=ApiResponse[list[ConfigItemOut]])
async def list_configs(
    service: AdminConfigServiceDep,
    admin: User = _admin,
    category: str | None = None,
) -> ApiResponse[list[ConfigItemOut]]:
    return ok(await service.list_configs(category))

@router.put("/configs", response_model=ApiResponse[list[ConfigItemOut]])
async def update_configs(
    body: ConfigUpdateRequest,
    service: AdminConfigServiceDep,
    admin: User = _admin,
) -> ApiResponse[list[ConfigItemOut]]:
    return ok(await service.update_configs(admin, body.items))
