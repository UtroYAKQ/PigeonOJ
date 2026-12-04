"""teams 路由子域：base。"""
from __future__ import annotations

import uuid

from fastapi import Depends, Query

from app.api.deps import (
    TeamServiceDep,
    get_current_user,
    get_optional_user,
)
from app.api.v1.teams import router
from app.core.exceptions import AUTH_NOT_LOGGED_IN, APIError
from app.models.user import User
from app.schemas.team import (
    TeamDetail,
    TeamSummary,
    TeamUpdate,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("", response_model=ApiResponse[PaginatedResponse[TeamSummary]])
async def list_teams(
    service: TeamServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    mine: bool = Query(default=False),
    user: User | None = Depends(get_optional_user),
) -> ApiResponse[PaginatedResponse[TeamSummary]]:
    """团队中心列表：默认仅公开在册团队（匿名可看）；mine=true 为「我的团队」
    勾选（须登录，匿名 401），返回本人在册的团队（公开 + 私有）。
    团队创建已收敛到组织端点 POST /orgs/{org_id}/teams（docs/contracts.md §5）。"""
    if mine and user is None:
        raise APIError(AUTH_NOT_LOGGED_IN, "查看我的团队需要登录", 401)
    items, total = await service.list_public_teams(
        user, page, page_size, keyword, mine=mine
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get("/mine", response_model=ApiResponse[PaginatedResponse[TeamSummary]])
async def list_my_teams(
    service: TeamServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamSummary]]:
    """我的团队列表（在册成员，创建时间倒序；keyword 模糊匹配团队名称）。"""
    items, total = await service.list_my_teams(user, page, page_size, keyword)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get("/{team_id}", response_model=ApiResponse[TeamDetail])
async def get_team(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamDetail]:
    """团队详情（成员可见）。"""
    return ok(await service.get_detail(user, team_id))

@router.put("/{team_id}", response_model=ApiResponse[TeamDetail])
async def update_team(
    team_id: uuid.UUID,
    body: TeamUpdate,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamDetail]:
    """编辑团队信息（team_creator / team_admin；缺省不动）。"""
    detail = await service.update(user, team_id, body)
    return ok(detail)

@router.delete("/{team_id}", response_model=ApiResponse[None])
async def disband_team(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """解散团队（软解散，仅创建者；清理全部团队授权与成员状态）。"""
    await service.disband(user, team_id)
    return ok(None)

@router.post("/{team_id}/exit", response_model=ApiResponse[None])
async def exit_team(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """主动退出（成员本人；创建者不可退出，只能解散）。"""
    await service.exit(user, team_id)
    return ok(None)
