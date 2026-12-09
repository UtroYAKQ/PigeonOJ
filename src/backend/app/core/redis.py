"""Redis 客户端与短生命周期数据读写。

Key 约定见 docs/operations.md「Redis 约定」：
- `email:code:<email>:<purpose>`  邮箱验证码 + 错误计数（不落库）
- `email:resend:<email>:<purpose>` 验证码重发间隔
- `session:<token_hash>`          会话热点缓存（token 哈希为 key，见 shared/security.py）
- `session:active:<token_hash>`   会话活跃节流标记（TTL 5min；到期回写 last_active_at）
- `login:fail:<email>`            登录失败计数（超次落库短时冻结，不再使用 Redis 锁定标记）
- `rank:contest:<id>`             榜单读缓存（权威在 contest_rankings，写路径主动失效）
- `sandbox:node:<id>`             沙箱节点运行时状态
- `upload:rate:<kind>:<user_id>`  文件上传固定窗口计数（频控）
- `social:rate:<kind>:<user_id>`  社交操作固定窗口计数（关注 / 取关 / 用户搜索）
- `verify_invite:<token>`         验题邀请链接载荷（problem_id + TTL）
- `verify_invite_problem:<pid>`   验题邀请反向索引（problem_id → token）

客户端按事件循环隔离：API 进程单循环、Judge Worker 每个任务 asyncio.run 独立循环、
心跳线程另有循环；aioredis 连接绑定创建时的循环，跨循环复用会报
「attached to a different loop」，因此循环切换时必须重建客户端。
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, TypeVar

import redis.asyncio as aioredis
from pydantic import BaseModel, ValidationError

from app.settings.config import get_settings

ModelT = TypeVar("ModelT", bound=BaseModel)

_client: aioredis.Redis | None = None
_client_loop_id: int | None = None

# Key 前缀约定（docs/operations.md「Redis 约定」）
SANDBOX_NODE_KEY_PREFIX = "sandbox:node:"
SESSION_KEY_PREFIX = "session:"
SESSION_ACTIVE_KEY_PREFIX = "session:active:"
EMAIL_CODE_KEY_PREFIX = "email:code:"
EMAIL_RESEND_KEY_PREFIX = "email:resend:"
RANK_CONTEST_KEY_PREFIX = "rank:contest:"
LOGIN_FAIL_KEY_PREFIX = "login:fail:"
UPLOAD_RATE_KEY_PREFIX = "upload:rate:"
SOCIAL_RATE_KEY_PREFIX = "social:rate:"
TEAM_INVITE_KEY_PREFIX = "team:invite:"
JUDGE_SELFTEST_KEY_PREFIX = "judge:selftest:"
JUDGE_COOLDOWN_KEY_PREFIX = "judge:cooldown:"
JUDGE_REQUEUE_KEY_PREFIX = "judge:requeue:"
JUDGE_ATTEMPTS_KEY_PREFIX = "judge:attempts:"
VERIFY_INVITE_KEY_PREFIX = "verify_invite:"
VERIFY_INVITE_PROBLEM_PREFIX = "verify_invite_problem:"


def get_redis() -> aioredis.Redis:
    """获取当前事件循环的 Redis 客户端（懒初始化，循环内单例）。"""
    global _client, _client_loop_id
    try:
        loop_id = id(asyncio.get_running_loop())
    except RuntimeError:
        loop_id = None  # 无运行中循环（如模块导入期）；仍返回缓存实例
    if _client is None or (loop_id is not None and _client_loop_id != loop_id):
        _client = aioredis.from_url(get_settings().redis_url, decode_responses=True)
        _client_loop_id = loop_id
    return _client


async def close_redis() -> None:
    """关闭 Redis 客户端（测试 / 应用退出时调用）。"""
    global _client, _client_loop_id
    if _client is not None:
        await _client.aclose()
        _client = None
        _client_loop_id = None


async def redis_get(key: str) -> str | None:
    return await get_redis().get(key)


async def redis_set(key: str, value: str, ttl_seconds: int | None = None) -> None:
    if ttl_seconds is not None:
        await get_redis().set(key, value, ex=ttl_seconds)
    else:
        await get_redis().set(key, value)


async def redis_delete(key: str) -> None:
    await get_redis().delete(key)


async def redis_ttl(key: str) -> int:
    """剩余 TTL（秒）：-2 不存在 / -1 无过期；调用方按 >0 判断可保留的原 TTL。"""
    return int(await get_redis().ttl(key))


async def redis_get_json(key: str) -> Any | None:
    raw = await redis_get(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


async def redis_set_json(key: str, value: Any, ttl_seconds: int | None = None) -> None:
    await redis_set(key, json.dumps(value, ensure_ascii=False), ttl_seconds)


async def redis_get_model(key: str, model: type[ModelT]) -> ModelT | None:
    """类型化读取：JSON 反序列化并校验为指定 model；缺失 / 数据损坏返回 None。"""
    raw = await redis_get(key)
    if raw is None:
        return None
    try:
        return model.model_validate_json(raw)
    except ValidationError:
        return None


async def redis_set_model(key: str, value: BaseModel, ttl_seconds: int | None = None) -> None:
    """类型化写入：model 序列化为 JSON（与 redis_get_model 键集对称）。"""
    await redis_set(key, value.model_dump_json(), ttl_seconds)


async def redis_incr(key: str, ttl_seconds: int | None = None) -> int:
    """自增计数；首次创建时若给定 TTL 则设置过期时间（用于登录失败窗口等）。"""
    r = get_redis()
    val = await r.incr(key)
    if val == 1 and ttl_seconds is not None:
        await r.expire(key, ttl_seconds)
    return val
