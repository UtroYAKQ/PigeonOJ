"""admin 路由子域：problem_sets。"""
from __future__ import annotations

from fastapi import Depends, Query

from app.api.deps import (
    ProblemSetServiceDep,
    get_current_user,
)
from app.api.v1.admin import router
from app.core.exceptions import PARAM_FORMAT_INVALID, APIError
from app.enums import ProblemSetStatus
from app.models.user import User
from app.schemas.problem_set import ProblemSetSummary
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/problem-sets", response_model=ApiResponse[PaginatedResponse[ProblemSetSummary]])
async def admin_list_problem_sets(
    service: ProblemSetServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: ProblemSetStatus | None = Query(default=None),
    ownership: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[ProblemSetSummary]]:
    """题单管理视图：admin 全量；其余管理角色仅本人创建（单一所有权模型）；
    ownership 过滤来源：solo=全站题单 / team=团队题单（非法值 1001）。"""
    if ownership not in (None, "solo", "team"):
        raise APIError(PARAM_FORMAT_INVALID, "ownership 参数不合法", 400)
    await service.require_site_admin(user)
    rows, total = await service.list_manage(
        user=user, page=page, page_size=page_size, keyword=keyword, status=status,
        ownership=ownership,
    )
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))
