"""题库路由（docs/contracts.md §7 /problems* 端点，统一前缀 /api/v1）。

验题提交端点 POST /problems/{id}/verify 在 judge 模块路由中注册
（创建判题提交并派发）。
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import Field, ValidationError

from app.api.deps import (
    ProblemServiceDep,
    TagServiceDep,
    get_current_user,
    get_optional_user,
)
from app.core.exceptions import AUTH_NOT_LOGGED_IN, APIError
from app.models.user import User
from app.schemas.problem import (
    BookmarkItem,
    BookmarkStatus,
    ProblemCreate,
    ProblemDetail,
    ProblemQuery,
    ProblemSummary,
    ProblemUpdate,
    SamplesUpdate,
    SpjOut,
    SpjUpdate,
    TagPublic,
    TestCaseListOut,
    TestCasesOut,
    TestCasesPatch,
    TestCasesUpdate,
    VerificationInviteOut,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok

router = APIRouter(tags=["problems"])


@router.get("/problems", response_model=ApiResponse[PaginatedResponse[ProblemSummary]])
async def list_problems(
    service: ProblemServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    tag: list[Annotated[str, Field(max_length=64)]] | None = Query(default=None, max_length=20),
    scope: str = Query(default="all"),
    status: str | None = Query(default=None),
    mine: bool = Query(default=False),
    ownership: str | None = Query(default=None),
    difficulty_min: int | None = Query(default=None, ge=0),
    difficulty_max: int | None = Query(default=None, ge=0),
    user: User | None = Depends(get_optional_user),
) -> ApiResponse[PaginatedResponse[ProblemSummary]]:
    try:
        query = ProblemQuery(
            page=page, page_size=page_size, keyword=keyword, tags=[name for name in (tag or []) if name],
            scope=scope, status=status,
            mine=mine, ownership=ownership,
            difficulty_min=difficulty_min, difficulty_max=difficulty_max,
        )
    except ValidationError as exc:  # pydantic 校验失败转 1001 信封
        raise APIError.bad_query(exc) from exc
    if query.scope == "mine" and user is None:
        raise APIError(AUTH_NOT_LOGGED_IN, "查看我的题目需要登录", 401)
    if query.mine and user is None:
        raise APIError(AUTH_NOT_LOGGED_IN, "查看我的题目需要登录", 401)
    items, total = await service.list_published_page(query, user)
    return ok(PaginatedResponse(items=items, total=total, page=query.page, page_size=query.page_size))


@router.post("/problems", response_model=ApiResponse[ProblemSummary])
async def create_problem(
    body: ProblemCreate,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSummary]:
    return ok(await service.create_summary(user, body))


@router.get("/problems/tags")
async def list_active_tags(
    service: TagServiceDep,
    keyword: str | None = Query(default=None, max_length=64),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=100),
) -> ApiResponse[list[TagPublic] | PaginatedResponse[TagPublic]]:
    """激活标签列表（public：打标选择器与题库筛选；docs/contracts.md §7.7）。

    注意必须先于 /problems/{problem_id} 注册，否则 tags 会被当作 uuid 解析。

    无 keyword / page / page_size：返回全量激活标签（向后兼容旧前端）。
    传入 page（同时传 page_size）：返回分页结果（带 keyword 搜索）。
    """
    if page is not None:
        # 分页模式：支持搜索
        if page_size is None:
            page_size = 20
        rows, total = await service.list_page(keyword, page, page_size)
        return ok(PaginatedResponse(
            items=[TagPublic.model_validate(row) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
        ))
    # 兼容模式：返回全量激活标签
    rows = await service.list_active()
    return ok([TagPublic.model_validate(row) for row in rows])


@router.get("/problems/bookmarks", response_model=ApiResponse[PaginatedResponse[BookmarkItem]])
async def list_problem_bookmarks(
    service: ProblemServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[BookmarkItem]]:
    """个人中心「错题本」：当前用户收藏的题目（含锁定记录）（分页 + 名称搜索）。

    必须先于 /problems/{problem_id} 注册，否则 bookmarks 会被当作 uuid 解析。
    """
    items, total = await service.list_bookmarks_page(
        user, keyword=keyword, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get("/problems/{problem_id}", response_model=ApiResponse[ProblemDetail])
async def get_problem(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User | None = Depends(get_optional_user),
) -> ApiResponse[ProblemDetail]:
    return ok(await service.get_detail_view(problem_id, user))


@router.get("/problems/{problem_id}/bookmark", response_model=ApiResponse[BookmarkStatus])
async def get_problem_bookmark(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User | None = Depends(get_optional_user),
) -> ApiResponse[BookmarkStatus]:
    """当前用户对某题的错题本收藏状态（未登录恒 False）。"""
    bookmarked = await service.get_bookmark_status(user, problem_id)
    return ok(BookmarkStatus(bookmarked=bookmarked))


@router.post("/problems/{problem_id}/bookmark", response_model=ApiResponse[BookmarkStatus])
async def add_problem_bookmark(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[BookmarkStatus]:
    """收藏到错题本（幂等）；校验当前练习权限，不可用 404。"""
    await service.add_bookmark(user, problem_id)
    return ok(BookmarkStatus(bookmarked=True))


@router.delete("/problems/{problem_id}/bookmark", response_model=ApiResponse[BookmarkStatus])
async def remove_problem_bookmark(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[BookmarkStatus]:
    """取消错题本收藏（幂等）。"""
    await service.remove_bookmark(user, problem_id)
    return ok(BookmarkStatus(bookmarked=False))


@router.put("/problems/{problem_id}", response_model=ApiResponse[ProblemSummary])
async def update_problem(
    problem_id: uuid.UUID, body: ProblemUpdate,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSummary]:
    return ok(await service.update_summary(user, problem_id, body))


@router.get("/problems/{problem_id}/test-cases", response_model=ApiResponse[TestCaseListOut])
async def get_test_cases(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TestCaseListOut]:
    """测试点列表（独立管理端点）：仅题目管理者（admin 或创建者）可读，普通用户 2003。

    详情响应一律不携带测试点；编辑器经本端点回读目标状态（暂存优先）。
    """
    return ok(await service.get_cases_managed(user, problem_id))


@router.put("/problems/{problem_id}/test-cases", response_model=ApiResponse[None])
async def update_test_cases(
    problem_id: uuid.UUID, body: TestCasesUpdate,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """全量替换暂存集（生效集不动，验题通过后晋升；行不可变不物理删除）。"""
    await service.replace_cases(user, problem_id, body)
    return ok(None)


@router.patch("/problems/{problem_id}/test-cases", response_model=ApiResponse[TestCasesOut])
async def patch_test_cases(
    problem_id: uuid.UUID, body: TestCasesPatch,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TestCasesOut]:
    """增量更新暂存集：只提交变化的测试点（带 id=修改 / 无 id=新增 / delete_ids=目标状态移除）。"""
    return ok(await service.patch_cases_view(user, problem_id, body))


@router.post("/problems/{problem_id}/test-cases/apply", response_model=ApiResponse[ProblemSummary])
async def apply_test_cases(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSummary]:
    """显式生效：把已通过验题的暂存集晋升为生效集（测试点与 SPJ 一并晋升；验题与晋升解耦）。"""
    return ok(await service.apply_cases_summary(user, problem_id))


@router.get("/problems/{problem_id}/spj", response_model=ApiResponse[SpjOut])
async def get_spj(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SpjOut]:
    """特判程序目标状态回读（暂存优先；仅题目管理者可读，docs/contracts.md §7.5）。"""
    return ok(await service.get_spj_managed(user, problem_id))


@router.put("/problems/{problem_id}/spj", response_model=ApiResponse[None])
async def update_spj(
    problem_id: uuid.UUID, body: SpjUpdate,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """设置 / 覆盖暂存特判程序（C++17 源码；生效集不动，验题通过后随 apply 晋升）。"""
    await service.replace_spj(user, problem_id, body)
    return ok(None)


@router.delete("/problems/{problem_id}/spj", response_model=ApiResponse[None])
async def delete_spj(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """暂存移除特判程序（写 pending_spj_oss_id=''，apply 晋升后生效集置 NULL）。"""
    await service.remove_spj(user, problem_id)
    return ok(None)


@router.put("/problems/{problem_id}/samples", response_model=ApiResponse[None])
async def update_samples(
    problem_id: uuid.UUID, body: SamplesUpdate,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    await service.replace_samples(user, problem_id, body)
    return ok(None)


@router.post("/problems/{problem_id}/publish", response_model=ApiResponse[ProblemSummary])
async def publish_problem(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSummary]:
    return ok(await service.publish_summary(user, problem_id))


@router.post("/problems/{problem_id}/archive", response_model=ApiResponse[ProblemSummary])
async def archive_problem(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSummary]:
    return ok(await service.archive_summary(user, problem_id))


@router.get("/verify-invites/{token}", response_model=ApiResponse[VerificationInviteOut])
async def resolve_verify_invite(token: str, service: ProblemServiceDep) -> ApiResponse[VerificationInviteOut]:
    return ok(await service.resolve_invite(token))
