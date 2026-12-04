"""admin 路由子域：orgs。"""
from __future__ import annotations

import uuid

from fastapi import Query

from app.api.deps import (
    OrgServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.models.user import User
from app.schemas.org import OrgAdminDetail, OrgAdminSummary, OrgMemberOut, OrgTeamAssign
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/orgs", response_model=ApiResponse[PaginatedResponse[OrgAdminSummary]])
async def admin_list_orgs(
    service: OrgServiceDep,
    admin: User = _admin,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[OrgAdminSummary]]:
    """组织管理列表（admin 全量，含已解散）：成员数 / 团队数 / 创建操作人昵称 / 状态。"""
    items, total = await service.admin_list(page, page_size, keyword, status)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get("/orgs/{org_id}", response_model=ApiResponse[OrgAdminDetail])
async def admin_get_org(
    org_id: uuid.UUID,
    service: OrgServiceDep,
    admin: User = _admin,
) -> ApiResponse[OrgAdminDetail]:
    """组织管理详情（免组织成员校验，含已解散）。"""
    return ok(await service.admin_get_detail(org_id))

@router.get("/orgs/{org_id}/members", response_model=ApiResponse[PaginatedResponse[OrgMemberOut]])
async def admin_list_org_members(
    org_id: uuid.UUID,
    service: OrgServiceDep,
    admin: User = _admin,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[OrgMemberOut]]:
    """组织成员列表（admin 管理视图；status 缺省 = 在册成员，keyword 模糊昵称）。"""
    items, total = await service.admin_list_members(org_id, status, page, page_size, keyword)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.put("/teams/{team_id}/org", response_model=ApiResponse[None])
async def admin_assign_team_org(
    team_id: uuid.UUID,
    body: OrgTeamAssign,
    service: OrgServiceDep,
    admin: User = _admin,
) -> ApiResponse[None]:
    """存量团队指派组织（迁移用；组织必须 active）。"""
    await service.admin_assign_team(team_id, body)
    return ok(None)
