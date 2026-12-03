"""管理后台日志：请求 / 登录 / 异常日志分页与清空。"""
from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.audit import ExceptionLog, LoginLog, RequestLog
from app.repositories.user import UserRepository
from app.repositories.audit import LogRepository
from app.schemas.admin import (
    ExceptionLogOut,
    LoginLogOut,
    RequestLogOut,
)
from app.utils.pagination import PaginatedResponse
from app.utils.request_meta import coerce_ua_info
from app.core.exceptions import (
    RESOURCE_NOT_FOUND,
    APIError,
)

LOG_TYPE_REQUEST = "request"
LOG_TYPE_LOGIN = "login"
LOG_TYPE_EXCEPTION = "exception"
LOG_MODELS: dict[str, type] = {
    LOG_TYPE_REQUEST: RequestLog,
    LOG_TYPE_LOGIN: LoginLog,
    LOG_TYPE_EXCEPTION: ExceptionLog,
}

class LogService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = LogRepository(db)
        self.users = UserRepository(db)

    async def _nickname_map(self, user_ids: list) -> dict:
        """页内 user_id → 昵称批量映射（无 user_id 的行自然缺失）。"""
        ids = [uid for uid in user_ids if uid]
        if not ids:
            return {}
        return await self.users.get_nicknames(ids)

    async def list(
        self, log_type: str, page: int, page_size: int, keyword: str | None,
        nickname: str | None, start: str | None, end: str | None,
    ) -> PaginatedResponse[RequestLogOut] | PaginatedResponse[LoginLogOut] | PaginatedResponse[ExceptionLogOut]:
        if log_type == LOG_TYPE_REQUEST:
            rows, total = await self.repo.list_request_logs(page, page_size, keyword, nickname, start, end)
            nicknames = await self._nickname_map([r.user_id for r in rows])
            items = [
                RequestLogOut(
                    id=str(r.id), request_id=r.request_id,
                    user_id=str(r.user_id) if r.user_id else None,
                    nickname=nicknames.get(r.user_id),
                    method=r.method, path=r.path, status_code=r.status_code,
                    ip_address=r.ip_address, location=r.location,
                    user_agent=r.user_agent,
                    device=coerce_ua_info((r.extra or {}).get("device")),
                    duration_ms=r.duration_ms,
                    created_at=r.created_at.isoformat(),
                )
                for r in rows
            ]
            return PaginatedResponse[RequestLogOut](items=items, total=total, page=page, page_size=page_size)
        if log_type == LOG_TYPE_LOGIN:
            rows, total = await self.repo.list_login_logs(page, page_size, keyword, nickname, start, end)
            nicknames = await self._nickname_map([r.user_id for r in rows])
            items = [
                LoginLogOut(
                    id=str(r.id), user_id=str(r.user_id) if r.user_id else None,
                    nickname=nicknames.get(r.user_id),
                    email=r.email, action=r.action, ip_address=r.ip_address,
                    location=r.location, user_agent=r.user_agent,
                    success=r.success, reason=r.reason, created_at=r.created_at.isoformat(),
                )
                for r in rows
            ]
            return PaginatedResponse[LoginLogOut](items=items, total=total, page=page, page_size=page_size)
        if log_type == LOG_TYPE_EXCEPTION:
            rows, total = await self.repo.list_exception_logs(page, page_size, keyword, nickname, start, end)
            items = [
                ExceptionLogOut(
                    id=str(r.id), level=r.level, message=r.message,
                    traceback=r.traceback, request_id=r.request_id,
                    user_id=str(r.user_id) if r.user_id else None,
                    created_at=r.created_at.isoformat(),
                )
                for r in rows
            ]
            return PaginatedResponse[ExceptionLogOut](items=items, total=total, page=page, page_size=page_size)
        raise APIError(RESOURCE_NOT_FOUND, "日志类型不存在", 404)

    async def clear(self, log_type: str) -> None:
        """一键清空指定类型日志（全表删除，admin 危险操作）。"""
        model = LOG_MODELS.get(log_type)
        if model is None:
            raise APIError(RESOURCE_NOT_FOUND, "日志类型不存在", 404)
        await self.repo.clear(model)
