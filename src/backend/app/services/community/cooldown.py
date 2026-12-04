"""社区频控：Redis 固定窗口冷却槽。"""
from __future__ import annotations

import uuid

from app.core.exceptions import APIError, RATE_LIMITED
from app.core.redis import get_redis
from app.services.community.constants import COOLDOWN_KEY_PREFIX


async def _claim_cooldown(
    kind: str, user_id: uuid.UUID, window_seconds: int, scope: str = ""
) -> None:
    """认领冷却槽（SETNX + TTL）；冷却中抛 4002（窗口内重复请求不重置 TTL）。

    scope 用于把冷却隔离到具体目标（如同一题解 / 同一父评论），避免跨场景误伤。
    """
    key = f"{COOLDOWN_KEY_PREFIX}{kind}:{user_id}{scope}"
    claimed = await get_redis().set(key, "1", nx=True, ex=max(1, window_seconds))
    if not claimed:
        raise APIError(RATE_LIMITED, "操作过于频繁，请稍后再试", 429)