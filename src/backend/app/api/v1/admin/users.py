"""admin 路由子域：users。"""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import Query

from app.api.deps import (
    SubmissionServiceDep,
    UserServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.core.exceptions import APIError
from app.enums import SubmissionStatus, SubmitType
from app.models.user import User
from app.schemas.admin import (
    FreezeRequest,
    OnlineUserOut,
    RoleUpdateRequest,
    StatusReasonRequest,
)
from app.schemas.judge import AdminSubmissionItem
from app.schemas.user import UserLookupOut, UserPublic
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/users", response_model=ApiResponse[PaginatedResponse[UserPublic]])
async def list_users(
    service: UserServiceDep,
    admin: User = _admin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = None,
    status: str | None = None,
) -> ApiResponse[PaginatedResponse[UserPublic]]:
    items, total = await service.admin_list_users(page, page_size, keyword, status)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get("/users/lookup", response_model=ApiResponse[list[UserLookupOut]])
async def lookup_user(
    service: UserServiceDep,
    admin: User = _admin,
    email: str = Query(..., min_length=3, max_length=254),
) -> ApiResponse[list[UserLookupOut]]:
    """按邮箱精确查找用户（admin；创建组织选择初始管理员用）。"""
    return ok(await service.lookup_by_email(email))

@router.get("/users/online", response_model=ApiResponse[PaginatedResponse[OnlineUserOut]])
async def list_online_users(
    service: UserServiceDep,
    admin: User = _admin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
) -> ApiResponse[PaginatedResponse[OnlineUserOut]]:
    """在线用户面板：10 分钟窗口内有活跃回写的有效会话（活跃时间倒序分页）。

    同设备去重下每行 = 一台在线设备（一个用户可多台设备同时在线，分行展示）。
    keyword 模糊匹配昵称 / 邮箱。
    """
    items, total = await service.admin_list_online_users(page, page_size, keyword)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get(
    "/submissions", response_model=ApiResponse[PaginatedResponse[AdminSubmissionItem]]
)
async def list_all_submissions(
    service: SubmissionServiceDep,
    admin: User = _admin,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    submit_type: str | None = Query(default=None, max_length=32),
    user_id: uuid.UUID | None = Query(default=None),
    problem_id: uuid.UUID | None = Query(default=None),
    submission_id: uuid.UUID | None = Query(default=None),
    problem_prefix: str | None = Query(None, pattern=r"^[a-fA-F0-9]{8}$"),
    submission_prefix: str | None = Query(None, pattern=r"^[a-fA-F0-9]{8}$"),
    contest_title: str | None = Query(None, max_length=128),
    source_name: str | None = Query(None, max_length=64),
    status: str | None = Query(default=None),
    language: str | None = Query(default=None, max_length=32),
    problem_scope: Literal["global", "team", "org", "personal"] | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=64),
) -> ApiResponse[PaginatedResponse[AdminSubmissionItem]]:
    """problem_scope 按提交入口过滤，source_name 匹配来源团队或组织名称。"""
    try:
        status_value = SubmissionStatus(status) if status else None
        submit_type_value = SubmitType(submit_type) if submit_type else None
    except ValueError as exc:
        raise APIError.bad_query(exc) from exc
    items, total = await service.list_admin_summaries(
        submit_type=submit_type_value, user_id=user_id, problem_id=problem_id,
        submission_id=submission_id, problem_prefix=problem_prefix,
        submission_prefix=submission_prefix, contest_title=contest_title, source_name=source_name,
        status=status_value, language=language, problem_scope=problem_scope,
        keyword=keyword, page=page, page_size=page_size,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.put("/users/{user_id}/roles", response_model=ApiResponse[None])
async def set_roles(
    user_id: uuid.UUID,
    body: RoleUpdateRequest,
    service: UserServiceDep,
    admin: User = _admin,
) -> ApiResponse[None]:
    await service.admin_set_roles(user_id, body.role_id)
    return ok(None)

@router.post("/users/{user_id}/ban", response_model=ApiResponse[None])
async def ban_user(
    user_id: uuid.UUID,
    service: UserServiceDep,
    body: StatusReasonRequest | None = None,
    admin: User = _admin,
) -> ApiResponse[None]:
    await service.admin_ban(user_id, body.reason if body else None)
    return ok(None)

@router.post("/users/{user_id}/unban", response_model=ApiResponse[None])
async def unban_user(
    user_id: uuid.UUID,
    service: UserServiceDep,
    admin: User = _admin,
) -> ApiResponse[None]:
    await service.admin_unban(user_id)
    return ok(None)

@router.post("/users/{user_id}/freeze", response_model=ApiResponse[None])
async def freeze_user(
    user_id: uuid.UUID,
    service: UserServiceDep,
    body: FreezeRequest | None = None,
    admin: User = _admin,
) -> ApiResponse[None]:
    await service.admin_freeze(
        user_id,
        body.reason if body else None,
        duration_minutes=body.duration_minutes if body else 15,
    )
    return ok(None)

@router.post("/users/{user_id}/unfreeze", response_model=ApiResponse[None])
async def unfreeze_user(
    user_id: uuid.UUID,
    service: UserServiceDep,
    admin: User = _admin,
) -> ApiResponse[None]:
    await service.admin_unfreeze(user_id)
    return ok(None)
