"""用户模块路由：认证（/auth*）+ 用户中心（/users/me*），统一前缀 /api/v1。

原 auth 模块已并入本模块；
API 路径保持不变（docs/contracts.md §4.6）。
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api.deps import (
    AuthServiceDep,
    CodeDraftServiceDep,
    CommunityServiceDep,
    UserEntryServiceDep,
    UserServiceDep,
    ProblemServiceDep,
    get_bearer_token,
    get_current_token_hash,
    get_current_user,
    get_optional_user,
)
from app.models.user import User
from app.schemas.code_draft import DraftContext, DraftLanguage, DraftOut, DraftWrite
from app.schemas.community import PlazaPostSummary, SolutionSummary
from app.schemas.problem import ProblemDetail
from app.schemas.user import (
    ChangeEmailRequest,
    ChangePasswordRequest,
    EmailCodeRequest,
    FollowStateOut,
    LoginRequest,
    LoginResult,
    PasswordConfirm,
    ProfileUpdate,
    RegisterRequest,
    ResetPasswordRequest,
    RecentSubmissionOut,
    SessionOut,
    UserPublic,
    UserPublicActivityOut,
    UserPublicProfileOut,
    UserSocialItemOut,
    UserStatsOut,
)
from app.utils.pagination import PaginatedResponse
from app.utils.request_meta import resolve_client_ip
from app.utils.response import ApiResponse, ok


router = APIRouter()
_auth = APIRouter(prefix="/auth", tags=["auth"])
_users = APIRouter(prefix="/users", tags=["users"])


def _client_meta(request: Request) -> tuple[str | None, str | None]:
    return resolve_client_ip(request), request.headers.get("user-agent")


@_users.get("/me/code-drafts/{problem_id}/{language}", response_model=ApiResponse[DraftOut | None])
async def get_code_draft(
    problem_id: uuid.UUID, language: DraftLanguage, context: Annotated[DraftContext, Query()],
    service: CodeDraftServiceDep, response: Response,
    user: User = Depends(get_current_user),
    invite: str | None = Header(None, alias="X-Verification-Invite", max_length=512),
) -> ApiResponse[DraftOut | None]:
    response.headers["Cache-Control"] = "private, no-store"
    return ok(await service.get(user, problem_id, language, context, invite))


@_users.put("/me/code-drafts/{problem_id}/{language}", response_model=ApiResponse[DraftOut])
async def put_code_draft(
    problem_id: uuid.UUID, language: DraftLanguage, context: Annotated[DraftContext, Query()],
    body: DraftWrite, service: CodeDraftServiceDep, response: Response,
    user: User = Depends(get_current_user),
    invite: str | None = Header(None, alias="X-Verification-Invite", max_length=512),
    if_absent: bool = Header(False, alias="X-Draft-If-Absent"),
) -> ApiResponse[DraftOut]:
    response.headers["Cache-Control"] = "private, no-store"
    return ok(await service.put(user, problem_id, language, body.code, context, invite, if_absent=if_absent))


# ---- 认证 ----


@_auth.post("/email-code", response_model=ApiResponse[None])
async def send_email_code(
    body: EmailCodeRequest,
    request: Request,
    service: AuthServiceDep,
) -> ApiResponse[None]:
    ip, ua = _client_meta(request)
    await service.send_email_code(body, ip, ua)
    return ok(None)


@_auth.post("/register", response_model=ApiResponse[None])
async def register(
    body: RegisterRequest,
    request: Request,
    service: AuthServiceDep,
) -> ApiResponse[None]:
    ip, ua = _client_meta(request)
    await service.register(body, ip, ua)
    return ok(None)


@_auth.post("/login", response_model=ApiResponse[LoginResult])
async def login(
    body: LoginRequest,
    request: Request,
    service: AuthServiceDep,
) -> ApiResponse[LoginResult]:
    ip, ua = _client_meta(request)
    return ok(await service.login(body, ip, ua))


@_auth.post("/logout", response_model=ApiResponse[None])
async def logout(
    request: Request,
    service: AuthServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    ip, ua = _client_meta(request)
    await service.logout(get_bearer_token(request), current_user, ip, ua)
    return ok(None)


@_auth.post("/reset-password", response_model=ApiResponse[None])
async def reset_password(
    body: ResetPasswordRequest,
    request: Request,
    service: AuthServiceDep,
) -> ApiResponse[None]:
    ip, ua = _client_meta(request)
    await service.reset_password(body, ip, ua)
    return ok(None)


@_auth.post("/change-password", response_model=ApiResponse[None])
async def change_password(
    body: ChangePasswordRequest,
    service: AuthServiceDep,
    current_token_hash: str = Depends(get_current_token_hash),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    await service.change_password(current_user, body, current_token_hash or None)
    return ok(None)


@_auth.post("/change-email", response_model=ApiResponse[None])
async def change_email(
    body: ChangeEmailRequest,
    request: Request,
    service: AuthServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    ip, ua = _client_meta(request)
    await service.change_email(current_user, body, ip, ua)
    return ok(None)


# ---- 用户中心 ----


@_users.get("/me", response_model=ApiResponse[UserPublic])
async def get_me(
    service: UserServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[UserPublic]:
    return ok(await service.get_me(current_user))


@_users.get("/me/stats", response_model=ApiResponse[UserStatsOut])
async def get_my_stats(
    problems: ProblemServiceDep,
    service: UserServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[UserStatsOut]:
    """个人做题统计：汇总 + 近一年每日活跃（热力图）。"""
    return ok(await service.get_stats(current_user, problems))


@_users.get("/me/problems/{problem_id}", response_model=ApiResponse[ProblemDetail])
async def get_my_entered_problem(
    problem_id: uuid.UUID,
    service: UserEntryServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[ProblemDetail]:
    """个人中心题目权限校验入口：本人提交过或收藏过的题目详情（错题本 / 最近提交共用）。"""
    return ok(await service.get_entered_problem_detail(current_user, problem_id))


@_users.get("/me/submissions", response_model=ApiResponse[PaginatedResponse[RecentSubmissionOut]])
async def list_my_submissions(
    service: UserEntryServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[RecentSubmissionOut]]:
    """本人最近提交（分页，排除验题）。"""
    items, total = await service.list_my_submissions(current_user, page=page, page_size=page_size)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@_users.put("/me", response_model=ApiResponse[UserPublic])
async def update_me(
    patch: ProfileUpdate,
    service: UserServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[UserPublic]:
    return ok(await service.update_profile(current_user, patch))


@_users.delete("/me", response_model=ApiResponse[None])
async def delete_me(
    body: PasswordConfirm,
    service: UserServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """注销账号（软注销，需密码确认）。"""
    await service.soft_delete(current_user, body.password)
    return ok(None)


@_users.get("/me/sessions", response_model=ApiResponse[list[SessionOut]])
async def list_sessions(
    service: UserServiceDep,
    current_token_hash: str = Depends(get_current_token_hash),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[list[SessionOut]]:
    return ok(await service.list_sessions(current_user, current_token_hash))


@_users.delete("/me/sessions/{session_id}", response_model=ApiResponse[None])
async def revoke_session(
    session_id: uuid.UUID,
    service: UserServiceDep,
    current_token_hash: str = Depends(get_current_token_hash),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    await service.revoke_session(current_user, session_id, current_token_hash)
    return ok(None)


@_users.delete("/me/sessions", response_model=ApiResponse[None])
async def revoke_other_sessions(
    service: UserServiceDep,
    current_token_hash: str = Depends(get_current_token_hash),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """下线其他设备：**物理删除**除当前会话外的全部会话行（与登出同语义），保留当前登录。"""
    await service.revoke_other_sessions(current_user, current_token_hash)
    return ok(None)


# ---- 用户社交（docs/contracts.md §4.2） ----


@_users.get("/search", response_model=ApiResponse[list[UserSocialItemOut]])
async def search_users(
    service: UserServiceDep,
    keyword: str = Query(min_length=1, max_length=64),
    current_user: User = Depends(get_current_user),
) -> ApiResponse[list[UserSocialItemOut]]:
    """按昵称模糊搜索可见用户（仅登录；不返回邮箱，避免邮箱枚举）。"""
    return ok(await service.search_users(current_user, keyword))


@_users.get(
    "/{user_id}/following",
    response_model=ApiResponse[PaginatedResponse[UserSocialItemOut]],
)
async def list_user_following(
    user_id: uuid.UUID,
    service: UserServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    viewer: User | None = Depends(get_optional_user),
) -> ApiResponse[PaginatedResponse[UserSocialItemOut]]:
    """某用户关注的人（公开；按关注时间倒序，仅可见账号）。"""
    items, total = await service.list_following(
        user_id, viewer, page=page, page_size=page_size, keyword=keyword
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@_users.get(
    "/{user_id}/followers",
    response_model=ApiResponse[PaginatedResponse[UserSocialItemOut]],
)
async def list_user_followers(
    user_id: uuid.UUID,
    service: UserServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    viewer: User | None = Depends(get_optional_user),
) -> ApiResponse[PaginatedResponse[UserSocialItemOut]]:
    """某用户的粉丝（公开；按关注时间倒序，仅可见账号）。"""
    items, total = await service.list_followers(
        user_id, viewer, page=page, page_size=page_size, keyword=keyword
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@_users.post("/{user_id}/follow", response_model=ApiResponse[FollowStateOut])
async def follow_user(
    user_id: uuid.UUID,
    service: UserServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[FollowStateOut]:
    """关注用户（幂等）。关注是纯关系信号，不授予任何权限。"""
    return ok(await service.follow(current_user, user_id))


@_users.delete("/{user_id}/follow", response_model=ApiResponse[FollowStateOut])
async def unfollow_user(
    user_id: uuid.UUID,
    service: UserServiceDep,
    current_user: User = Depends(get_current_user),
) -> ApiResponse[FollowStateOut]:
    """取消关注（幂等）。"""
    return ok(await service.unfollow(current_user, user_id))


# ---- 对外个人主页（公开；docs/contracts.md §4.3） ----


@_users.get("/{user_id}", response_model=ApiResponse[UserPublicProfileOut])
async def get_user_public_profile(
    user_id: uuid.UUID,
    service: UserServiceDep,
    viewer: User | None = Depends(get_optional_user),
) -> ApiResponse[UserPublicProfileOut]:
    """对外个人主页资料（匿名可访问；仅公开社交字段与关注计数）。"""
    return ok(await service.get_public_profile(user_id, viewer))


@_users.get("/{user_id}/activity", response_model=ApiResponse[UserPublicActivityOut])
async def get_user_public_activity(
    user_id: uuid.UUID,
    service: UserServiceDep,
) -> ApiResponse[UserPublicActivityOut]:
    """对外个人主页题海星图（仅每日提交 / 通过聚合，不含提交明细）。"""
    return ok(await service.get_public_activity(user_id))


@_users.get(
    "/{user_id}/solutions",
    response_model=ApiResponse[PaginatedResponse[SolutionSummary]],
)
async def list_user_public_solutions(
    user_id: uuid.UUID,
    service: CommunityServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ApiResponse[PaginatedResponse[SolutionSummary]]:
    """某作者的公开题解（仅 published 且题目全站公开可见）。"""
    items, total = await service.list_author_solutions(user_id, page, page_size)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@_users.get(
    "/{user_id}/plaza-posts",
    response_model=ApiResponse[PaginatedResponse[PlazaPostSummary]],
)
async def list_user_public_plaza_posts(
    user_id: uuid.UUID,
    service: CommunityServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ApiResponse[PaginatedResponse[PlazaPostSummary]]:
    """某作者已发布的广场内容（removed 不展示）。"""
    items, total = await service.list_author_plaza_posts(user_id, page, page_size)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


router.include_router(_auth)
router.include_router(_users)
