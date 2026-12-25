"""认证授权依赖与权限检查（RBAC 应用层分支判定，docs/architecture.md §5）。

- 会话 Token 从 Authorization: Bearer <token> 提取，哈希后查 user_sessions（有效 / 未过期 / 未撤销）
- 会话热点缓存：Redis `session:<token_hash>` → user_id，TTL 与会话过期时间一致
- 会话活跃回写：Redis `session:active:<token_hash>` 节流阀（TTL 30s），到期回写 last_active_at
- 账号状态：frozen（短时，到期自动恢复）/ banned / deleted 拦截接口访问

"""
from __future__ import annotations

import ipaddress
import json
import logging
import uuid
from datetime import datetime

from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.repositories.session import SessionRepository
from app.repositories.user import UserRepository
from app.core.database import SessionLocal, get_db
from app.core.exceptions import (
    AUTH_FORBIDDEN,
    AUTH_NOT_LOGGED_IN,
    AUTH_SESSION_EXPIRED,
    APIError,
)
from app.core.redis import (
    SESSION_ACTIVE_KEY_PREFIX,
    SESSION_KEY_PREFIX,
    get_redis,
    redis_get,
    redis_set,
)
from app.enums import UserStatus
from app.utils.datetime import ensure_utc, utcnow
from app.utils.security import hash_token

logger = logging.getLogger(__name__)

_SESSION_CACHE_TTL_BUFFER = 60  # 秒；缓存 TTL 略长于数据库过期时间，避免边界竞态
_ACTIVITY_WRITE_INTERVAL_SECONDS = 30
_RELEASE_OWN_ACTIVITY_CLAIM = (
    "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) end return 0"
)

# 用户最小快照：认证每请求读取的资料/状态；封禁、解封、注销与资料变更主动失效。
# 快照不含 password，写路径必须重新从 DB 加载 User（见 profile / auth_cases）。
_USER_SNAPSHOT_KEY_PREFIX = "user:snapshot:"
_USER_SNAPSHOT_TTL_SECONDS = 15
_USER_SNAPSHOT_FIELDS = (
    "id",
    "email",
    "email_verified",
    "nickname",
    "avatar_url",
    "signature",
    "affiliation",
    "theme",
    "editor_font_size",
    "editor_font_family",
    "editor_theme",
    "status",
    "frozen_until",
    "last_login_at",
    "created_at",
    "updated_at",
)


def _parse_snapshot_datetime(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _snapshot_to_user(data: dict) -> User:
    user = User()
    user.id = uuid.UUID(str(data["id"]))
    user.email = str(data["email"])
    user.email_verified = bool(data.get("email_verified", False))
    user.password = ""  # 快照不缓存密码；写路径必须重新加载 DB User
    user.nickname = str(data["nickname"])
    user.avatar_url = data.get("avatar_url")
    user.signature = data.get("signature")
    user.affiliation = data.get("affiliation")
    user.theme = str(data["theme"])
    user.editor_font_size = int(data.get("editor_font_size", 14))
    user.editor_font_family = str(data["editor_font_family"])
    user.editor_theme = str(data["editor_theme"])
    user.status = str(data["status"])
    user.frozen_until = _parse_snapshot_datetime(data.get("frozen_until"))
    user.last_login_at = _parse_snapshot_datetime(data.get("last_login_at"))
    user.created_at = _parse_snapshot_datetime(data.get("created_at"))
    user.updated_at = _parse_snapshot_datetime(data.get("updated_at"))
    return user


async def invalidate_user_snapshot(user_id: uuid.UUID) -> None:
    """用户资料 / 状态变更后失效快照；Redis 异常时由 15s TTL 兜底。"""
    try:
        await get_redis().delete(f"{_USER_SNAPSHOT_KEY_PREFIX}{user_id}")
    except Exception:  # noqa: BLE001 - 缓存失效失败不阻断业务
        logger.warning("用户快照缓存失效失败 user=%s", user_id, exc_info=True)


async def _load_user_snapshot(db: AsyncSession, user_id: uuid.UUID) -> User:
    """优先读 Redis 快照；未命中回源 DB 并写入短 TTL 缓存。"""
    cache_key = f"{_USER_SNAPSHOT_KEY_PREFIX}{user_id}"
    try:
        raw = await redis_get(cache_key)
    except Exception:  # noqa: BLE001 - Redis 抖动降级查库
        raw = None
    if raw:
        try:
            return _snapshot_to_user(json.loads(raw))
        except (ValueError, KeyError, TypeError):
            logger.warning("用户快照解析失败，回源数据库 user=%s", user_id, exc_info=True)
    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise APIError(AUTH_NOT_LOGGED_IN, "用户不存在", 401)
    try:
        payload = {field: getattr(user, field) for field in _USER_SNAPSHOT_FIELDS}
        await redis_set(
            cache_key,
            json.dumps(payload, default=str),
            _USER_SNAPSHOT_TTL_SECONDS,
        )
    except Exception:  # noqa: BLE001 - 缓存写入失败不影响认证
        logger.warning("用户快照写入失败 user=%s", user_id, exc_info=True)
    return user


# 认证成功后 user_id 在 request.state 上的键名（写：_load_user；读：请求日志中间件落库）
REQUEST_STATE_USER_ID = "log_user_id"



def parse_client_ip(host: str | None) -> str | None:
    """INET 列只接受合法 IP；解析失败（如测试客户端 hostname）返回 None。"""
    if not host:
        return None
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        return None


def get_bearer_token(request: Request) -> str | None:
    """从 Authorization 头提取 Bearer Token。"""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[len("Bearer "):].strip()
    return None


async def _touch_session_activity(token_hash: str) -> None:
    """同一会话每 30 秒至多回写一次；辅助写入失败不影响认证。"""
    throttle_key = f"{SESSION_ACTIVE_KEY_PREFIX}{token_hash}"
    claim = uuid.uuid4().hex
    try:
        if not await get_redis().set(throttle_key, claim, ex=_ACTIVITY_WRITE_INTERVAL_SECONDS, nx=True):
            return
    except Exception:
        # Redis 不可用时不依赖节流锁，仍尝试记录活动。
        logger.debug("会话活跃节流 Redis 不可用", exc_info=True)

    committed = False
    try:
        async with SessionLocal() as activity_db:
            await SessionRepository(activity_db).touch_activity(token_hash, utcnow())
            await activity_db.commit()
            committed = True
    except Exception:
        logger.warning("会话活跃回写失败（不影响本次请求）", exc_info=True)
    finally:
        if not committed:
            # 立即允许重试；慢事务失败时不能清掉下一批请求取得的新标记。
            try:
                await get_redis().eval(_RELEASE_OWN_ACTIVITY_CLAIM, 1, throttle_key, claim)
            except Exception:
                logger.debug("会话活跃节流标记释放失败，等待过期", exc_info=True)


async def _load_user(request: Request, db: AsyncSession, raw_token: str) -> User:
    """加载并验证用户会话（Redis 热点缓存 → 数据库回源）。

    认证成功时把 user_id 写入 request.state：请求日志中间件落库时读取，
    使 request_logs.user_id 与操作人关联（匿名请求保持 NULL）。
    """
    token_hash = hash_token(raw_token)

    # 1) Redis 热点缓存命中（缓存不可用时回退数据库，避免 Redis 抖动导致全站鉴权 500）
    cache_key = f"{SESSION_KEY_PREFIX}{token_hash}"
    try:
        cached_user_id = await redis_get(cache_key)
    except Exception:
        logger.warning("会话热点缓存读取失败，回退数据库校验", exc_info=True)
        cached_user_id = None
    if cached_user_id:
        user_id = uuid.UUID(cached_user_id)
    else:
        # 2) 回源数据库校验会话
        session = await SessionRepository(db).get_valid_by_token(token_hash, utcnow())
        if session is None:
            raise APIError(AUTH_SESSION_EXPIRED, "会话已过期或失效，请重新登录", 401)
        user_id = session.user_id
        # 写入热点缓存（TTL 与会话剩余有效期对齐）；expires_at 读回为 aware（TIMESTAMPTZ），
        # 历史行 / 驱动差异可能出现 naive，统一按 UTC 归一后再作差（naive - aware 直接 TypeError）
        expires_at = ensure_utc(session.expires_at)
        ttl = int((expires_at - utcnow()).total_seconds()) + _SESSION_CACHE_TTL_BUFFER
        try:
            await redis_set(cache_key, str(user_id), max(ttl, 1))
        except Exception:
            logger.warning("会话热点缓存写入失败，忽略", exc_info=True)

    user = await _load_user_snapshot(db, user_id)

    # 账号状态拦截（frozen / banned / deleted 语义见 docs/contracts.md §4.3）
    # frozen 为短时封禁：frozen_until 已到期视为恢复 active（只读判定不回写，状态在下次登录时治愈）
    if user.status == UserStatus.FROZEN:
        frozen_active = user.frozen_until is None or user.frozen_until > utcnow()
        if frozen_active:
            raise APIError(AUTH_FORBIDDEN, "账号状态异常，请联系管理员", 403)
    elif user.status != UserStatus.ACTIVE:
        raise APIError(AUTH_FORBIDDEN, "账号状态异常，请联系管理员", 403)

    # 只有通过账号状态检查的会话才续活。
    await _touch_session_activity(token_hash)
    setattr(request.state, REQUEST_STATE_USER_ID, user.id)
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        # Transaction-local attribution never persists on pooled connections.
        await db.execute(
            text("SELECT set_config('pigeon.actor', :actor, true), set_config('pigeon.request', :rid, true)"),
            {"actor": str(user.id), "rid": getattr(request.state, "request_id", "")},
        )
    return user


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """认证依赖：返回当前登录用户；未登录 / 会话失效 / 账号状态异常时抛 20xx。"""
    raw_token = get_bearer_token(request)
    if not raw_token:
        raise APIError(AUTH_NOT_LOGGED_IN, "未登录", 401)
    return await _load_user(request, db, raw_token)


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """可选认证：匿名返回 None；携带了 Token 则必须有效（过期 / 无效仍抛 20xx）。"""
    raw_token = get_bearer_token(request)
    if not raw_token:
        return None
    return await _load_user(request, db, raw_token)

