"""管理/运维域服务：系统配置/日志/沙箱状态/举报处理。"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import ReportStatus
from app.models.audit import ExceptionLog, LoginLog, RequestLog
from app.models.user import User
from app.repositories.admin import ReportRepository
from app.repositories.community import (
    CodeShareRepository,
    CommentRepository,
    SolutionRepository,
)
from app.repositories.problem import ProblemRepository
from app.repositories.user import UserRepository
from app.repositories.audit import LogRepository
from app.repositories.system_config import ConfigRepository
from app.services.system_config import invalidate_config_cache
from app.services.team import TeamService
from app.services.team_space import TeamSpaceService
from app.schemas.admin import (
    ConfigItemOut,
    ConfigUpdateItem,
    ExceptionLogOut,
    LoginLogOut,
    ReportOut,
    RequestLogOut,
    SandboxNodeOut,
)
from app.schemas.team import TeamAdminDetail, TeamAdminSummary
from app.utils.pagination import PaginatedResponse
from app.utils.request_meta import coerce_ua_info
from app.core.exceptions import (
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
    APIError,
)
from app.core.redis import SANDBOX_NODE_KEY_PREFIX, get_redis

logger = logging.getLogger(__name__)

# 日志类型 → ORM 模型映射（list / clear 共用；键与 /admin/logs/{type} path 参数一致）
LOG_TYPE_REQUEST = "request"
LOG_TYPE_LOGIN = "login"
LOG_TYPE_EXCEPTION = "exception"
LOG_MODELS: dict[str, type] = {
    LOG_TYPE_REQUEST: RequestLog,
    LOG_TYPE_LOGIN: LoginLog,
    LOG_TYPE_EXCEPTION: ExceptionLog,
}

# 敏感配置键后缀：列表返回时掩码，更新时该值表示「保持原值」
_PASSWORD_KEY_SUFFIX = ".password"
_PASSWORD_MASK = "******"


def _is_secret_key(config_key: str) -> bool:
    return config_key.endswith(_PASSWORD_KEY_SUFFIX)


class AdminConfigService:
    """管理后台专用的配置服务：在平台配置读取之上扩展列表查询与更新。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = ConfigRepository(db)
        self.users = UserRepository(db)

    async def list_configs(self, category: str | None) -> list[ConfigItemOut]:
        rows = await self.repo.list_by_category(category)
        # 修改人：关联 users 取昵称（updated_by 为 UUID）
        updater_ids = {r.updated_by for r in rows if r.updated_by}
        updater_names = await self.users.get_nicknames(list(updater_ids))
        return [
            ConfigItemOut(
                id=str(r.id),
                category=r.category,
                config_key=r.config_key,
                config_value=_PASSWORD_MASK
                if _is_secret_key(r.config_key) and r.config_value
                else r.config_value,
                description=r.description,
                updated_by=updater_names.get(r.updated_by) if r.updated_by else None,
                updated_at=r.updated_at.isoformat(),
            )
            for r in rows
        ]

    async def update_configs(self, admin: User, items: list[ConfigUpdateItem]) -> list[ConfigItemOut]:
        updated_keys: list[tuple[str, str]] = []
        rows = await self.repo.get_by_ids([item.id for item in items])
        by_id = {str(row.id): row for row in rows}
        for item in items:
            row = by_id.get(str(item.id))
            if row is None:
                raise APIError(RESOURCE_NOT_FOUND, f"配置不存在：{item.id}", 404)
            value = item.config_value
            # 敏感键：提交掩码值视为「未修改」，避免把密文回写覆盖真实值
            if _is_secret_key(row.config_key) and value == _PASSWORD_MASK:
                continue
            row.config_value = value
            row.updated_by = admin.id
            updated_keys.append((row.category, row.config_key))
        await self.db.flush()
        # 写后失效进程内配置缓存（ConfigService TTL 缓存与 /site-config 公共缓存）
        for category, config_key in updated_keys:
            invalidate_config_cache(category, config_key)
        return await self.list_configs(None)


class LogService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = LogRepository(db)

    async def _nickname_map(self, user_ids: list) -> dict:
        """页内 user_id → 昵称批量映射（无 user_id 的行自然缺失）。"""
        ids = [uid for uid in user_ids if uid]
        if not ids:
            return {}
        rows = await self.db.execute(select(User.id, User.nickname).where(User.id.in_(ids)))
        return {uid: nickname for uid, nickname in rows.all()}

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


class SandboxService:
    """沙箱节点状态：在线节点来自 gRPC 网关注册表，Redis 心跳视图用于运维面板。"""

    async def list_nodes(self) -> list[SandboxNodeOut]:
        """在线节点（与 /sandbox/health 原有语义一致：进程内注册表实时连接）。"""
        # 延迟导入：rpc 网关模块持有引擎与注册表单例，且其依赖链会回引 services，
        # 顶部导入会形成真实循环（docs/architecture.md 服务层导入约定）。
        from app.rpc.judge_gateway import REGISTRY

        return [conn.to_payload() for conn in REGISTRY.list_nodes()]

    async def status(self) -> list[SandboxNodeOut]:
        r = get_redis()
        keys = [key async for key in r.scan_iter(f"{SANDBOX_NODE_KEY_PREFIX}*", count=100)]
        if not keys:
            return []
        raws = await r.mget(*keys)
        nodes: list[SandboxNodeOut] = []
        for raw in raws:
            if not raw:
                continue
            try:
                data = json.loads(raw)
                nodes.append(SandboxNodeOut(**data))
            except Exception:
                logger.warning("sandbox node key 解析失败", exc_info=True)
        return nodes


class ReportService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = ReportRepository(db)
        # 举报内容摘要回填所需的邻域聚合仓储（构造期一次性装配，方法体不自构）
        self.users = UserRepository(db)
        self.solutions = SolutionRepository(db)
        self.code_shares = CodeShareRepository(db)
        self.comments = CommentRepository(db)
        self.problems = ProblemRepository(db)

    async def list(self, page: int, page_size: int, status: str | None) -> PaginatedResponse[ReportOut]:
        rows, total = await self.repo.list_page(page, page_size, status)
        reporter_ids = {r.reporter_id for r in rows}
        nicknames = await self.users.get_nicknames(list(reporter_ids))
        summaries = await self._target_summaries(rows)
        items = [self._to_out(row, nicknames, summaries) for row in rows]
        return PaginatedResponse[ReportOut](items=items, total=total, page=page, page_size=page_size)

    async def get(self, report_id: uuid.UUID) -> ReportOut:
        """单条举报详情（举报详情页按 id 直接打开，无需先经列表）。"""
        report = await self.repo.get_by_id(report_id)
        if report is None:
            raise APIError(RESOURCE_NOT_FOUND, "举报不存在", 404)
        nicknames = await self.users.get_nicknames([report.reporter_id])
        summaries = await self._target_summaries([report])
        return self._to_out(report, nicknames, summaries)

    def _to_out(
        self,
        row,
        nicknames: dict[uuid.UUID, str],
        summaries: dict[uuid.UUID, str],
    ) -> ReportOut:
        return ReportOut(
            id=str(row.id),
            target_type=row.target_type,
            target_id=str(row.target_id),
            target_summary=summaries.get(row.target_id),
            reporter_nickname=nicknames.get(row.reporter_id, "未知用户"),
            reason=row.reason,
            status=row.status,
            handled_by=str(row.handled_by) if row.handled_by else None,
            handled_at=row.handled_at.isoformat() if row.handled_at else None,
            created_at=row.created_at.isoformat(),
        )

    async def _target_summaries(self, rows: list) -> dict[uuid.UUID, str]:
        """回填被举报内容摘要（题解标题 / 代码分享标题 / 评论正文截断 / 题目标题；community.md）。"""
        from app.models.community import CodeShare

        solution_ids = [r.target_id for r in rows if r.target_type == "solution"]
        code_share_ids = [r.target_id for r in rows if r.target_type == "code_share"]
        comment_ids = [r.target_id for r in rows if r.target_type == "comment"]
        problem_ids = [r.target_id for r in rows if r.target_type == "problem"]
        summaries: dict[uuid.UUID, str] = {}
        for row in await self.solutions.get_by_ids(list(dict.fromkeys(solution_ids))):
            summaries[row.id] = row.title[:100]
        for row in await self.code_shares.get_by_ids(
            list(dict.fromkeys(code_share_ids))
        ):
            summaries[row.id] = row.title[:100]
        for row in await self.comments.get_by_ids(list(dict.fromkeys(comment_ids))):
            summaries[row.id] = row.content[:100]
        for pid, title in (await self.problems.get_titles(list(dict.fromkeys(problem_ids)))).items():
            summaries[pid] = title[:100]
        return summaries

    async def handle(self, report_id: uuid.UUID, admin: User, action: str) -> None:
        """处理举报：handled（通过）/ ignored（驳回），见 docs/contracts.md §11。"""
        report = await self.repo.get_by_id(report_id)
        if report is None:
            raise APIError(RESOURCE_NOT_FOUND, "举报不存在", 404)
        if report.status != ReportStatus.PENDING:
            raise APIError(RESOURCE_STATE_CONFLICT, "该举报已处理", 409)
        report.status = action
        report.handled_by = admin.id
        report.handled_at = datetime.now()
        await self.db.flush()

class TeamAdminService:
    """管理后台团队视图门面：团队基础信息 + 团队空间资源计数（组合层用例服务）。"""

    def __init__(self, teams: TeamService, space: TeamSpaceService) -> None:
        self.teams = teams
        self.space = space

    async def list_teams(
        self,
        page: int,
        page_size: int,
        keyword: str | None = None,
        status: object | None = None,
    ) -> tuple[list[TeamAdminSummary], int]:
        """团队管理列表（admin 全量，含已解散）：一次装配资源计数。"""
        items, total = await self.teams.admin_list_teams(page, page_size, keyword, status)
        await self._fill_counts(items)
        return items, total

    async def get_team(self, team_id: uuid.UUID) -> TeamAdminDetail:
        """团队管理详情（admin 免成员校验，含已解散团队）：附资源计数。"""
        detail = await self.teams.admin_get_detail(team_id)
        await self._fill_counts([detail])
        return detail

    async def _fill_counts(self, items: list) -> None:
        counts = await self.space.count_team_resources([item.id for item in items])
        for item in items:
            item.problem_count = counts.get(item.id, {}).get("problems", 0)
            item.problem_set_count = counts.get(item.id, {}).get("sets", 0)
            item.contest_count = counts.get(item.id, {}).get("contests", 0)
