"""teams 路由子域：members。"""
from __future__ import annotations

import uuid

from fastapi import Depends, Query

from app.api.deps import (
    TeamServiceDep,
    get_current_user,
)
from app.api.v1.teams import router
from app.models.user import User
from app.schemas.team import (
    TeamAdminFlag,
    TeamMemberNote,
    TeamMemberOut,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/{team_id}/members", response_model=ApiResponse[PaginatedResponse[TeamMemberOut]])
async def list_members(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamMemberOut]]:
    """成员列表（team 角色可查；带创建者 / 管理员标记；keyword 模糊昵称）。"""
    items, total = await service.list_members(user, team_id, status, page, page_size, keyword)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.put("/{team_id}/members/{user_id}/admin", response_model=ApiResponse[None])
async def set_member_admin(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    body: TeamAdminFlag,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """分配 / 取消团队管理员（创建者或站点 admin 兜底；分配即写授权，取消即删除）。

    方法与组织端点 PUT /orgs/{id}/members/{uid}/admin 对齐（幂等置位语义用 PUT）。
    """
    await service.set_admin(user, team_id, user_id, body)
    return ok(None)

@router.put("/{team_id}/members/{user_id}/note", response_model=ApiResponse[None])
async def set_member_note(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    body: TeamMemberNote,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """设置成员备注（本人可备注自己；团队创建者 / 管理员可备注任意成员；空串 = 清除）。"""
    await service.set_member_note(user, team_id, user_id, body)
    return ok(None)

@router.delete("/{team_id}/members/{user_id}", response_model=ApiResponse[None])
async def kick_member(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """踢出成员（team_creator / team_admin；清理成员状态与团队授权）。"""
    await service.kick(user, team_id, user_id)
    return ok(None)
