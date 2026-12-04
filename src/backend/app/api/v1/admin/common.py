"""管理后台路由共享依赖与类型别名。"""
from __future__ import annotations

from fastapi import Depends

from app.api.deps import (
    get_current_admin,
)
from app.schemas.admin import (
    ExceptionLogOut,
    LoginLogOut,
    RequestLogOut,
)
from app.utils.pagination import PaginatedResponse

_admin = Depends(get_current_admin)
LogPage = PaginatedResponse[RequestLogOut] | PaginatedResponse[LoginLogOut] | PaginatedResponse[ExceptionLogOut]
