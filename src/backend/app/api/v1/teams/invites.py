"""teams 路由子域：invites。"""
from __future__ import annotations

import uuid

from fastapi import Depends

from app.api.deps import (
    TeamServiceDep,
    get_current_user,
)
from app.api.v1.teams import router
from app.models.user import User
from app.schemas.team import (
    TeamInviteCreated,
    TeamInviteResolved,
)
from app.utils.response import ApiResponse, ok


@router.get("/invites/{token}", response_model=ApiResponse[TeamInviteResolved])
async def resolve_invite(token: str, service: TeamServiceDep) -> ApiResponse[TeamInviteResolved]:
    """解析邀请链接（public）：返回团队与有效期（落地页展示用）。"""
    return ok(await service.resolve_invite(token))

@router.post("/{team_id}/invites", response_model=ApiResponse[TeamInviteCreated])
async def create_invite(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamInviteCreated]:
    """生成邀请链接（team_creator / team_admin；写 Redis，TTL 取配置）。"""
    return ok(await service.create_invite(user, team_id))
