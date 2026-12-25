"""Shared Redis snapshots, with PostgreSQL the sole authoritative store.

A committed writer claims fresh per-category markers, reloads committed SQL
columns, then atomically publishes only if every marker is still its own.
Readers use a distinct fill marker so neither an older reader nor an older
writer can overwrite a newer publication. A failed synchronization is an
explicit partial-success error: the database commit cannot be rolled back.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import APIError, SYSTEM_UPSTREAM_FAILURE
from app.core.redis import get_redis

logger = logging.getLogger(__name__)

_CONFIG_CACHE_PREFIX = "system:config:v1:"
_CACHE_TTL_SECONDS = 30
_REDIS_TIMEOUT_SECONDS = 0.25
_WRITE_TIMEOUT_SECONDS = 3
_WRITE_RETRIES = 4
_FILL_PREFIX = "fill:"
_WRITE_PREFIX = "write:"
_PENDING_CATEGORIES = "system_config_cache_sync"
SECRET_CONFIG_KEY_SUFFIX = ".password"

CategoryValues = dict[str, Any]
CategoryLoader = Callable[[list[str]], Awaitable[dict[str, CategoryValues]]]
CategoryValidator = Callable[[CategoryValues], None]

# Preserve the marker expiry: a slow fill cannot extend the stale window
# following a synchronization failure.
_PUBLISH_IF_CURRENT = """
for i = 1, #KEYS do
    if redis.call('GET', KEYS[i]) ~= ARGV[1] then return 0 end
end
for i = 1, #KEYS do
    redis.call('SET', KEYS[i], ARGV[i+1], 'KEEPTTL')
end
return 1
"""

_REPLACE_MARKERS = """
for i = 1, #KEYS do
    redis.call('SET', KEYS[i], ARGV[1], 'EX', ARGV[2])
end
return 1
"""

_CLAIM_READ_BATCH = """
for i = 1, #KEYS do
    local current = redis.call('GET', KEYS[i])
    if ARGV[2*i+1] == '0' then
        if current then return 0 end
    elseif current ~= ARGV[2*i+2] then
        return 0
    end
end
for i = 1, #KEYS do
    redis.call('SET', KEYS[i], ARGV[1], 'EX', ARGV[2])
end
return 1
"""


def is_secret_config_key(key: str) -> bool:
    """Match the existing admin password mask convention."""
    return key.endswith(SECRET_CONFIG_KEY_SUFFIX)


def schedule_config_cache_sync(db: AsyncSession, category: str) -> None:
    """Register a category requiring postcommit synchronization (including retries)."""
    db.info.setdefault(_PENDING_CATEGORIES, set()).add(category)


def config_cache_pending(db: AsyncSession, category: str) -> bool:
    """Never publish or read a cached snapshot in a transaction changing it."""
    return category in db.info.get(_PENDING_CATEGORIES, ())


def _encode(values: CategoryValues) -> str:
    # SQL already excludes secrets; enforce this again at the Redis boundary.
    if any(is_secret_config_key(key) for key in values):
        raise ValueError("Secret config value must not be published")
    return json.dumps(values, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


async def _publish_committed_categories(categories: list[str], load: CategoryLoader) -> None:
    """Synchronize complete category snapshots after COMMIT; retry superseded writes."""
    keys = [_CONFIG_CACHE_PREFIX + category for category in categories]
    redis = get_redis()
    async with asyncio.timeout(_WRITE_TIMEOUT_SECONDS):
        for _ in range(_WRITE_RETRIES):
            marker = _WRITE_PREFIX + uuid.uuid4().hex
            await asyncio.wait_for(
                redis.eval(_REPLACE_MARKERS, len(keys), *keys, marker, _CACHE_TTL_SECONDS),
                timeout=_REDIS_TIMEOUT_SECONDS,
            )
            # The previous transaction is committed. Raw SQL columns are loaded
            # afresh, so a delayed writer cannot publish its own superseded data.
            values = await load(categories)
            published = await asyncio.wait_for(
                redis.eval(
                    _PUBLISH_IF_CURRENT, len(keys), *keys, marker,
                    *(_encode(values[category]) for category in categories),
                ),
                timeout=_REDIS_TIMEOUT_SECONDS,
            )
            if published:
                return
        raise RuntimeError("Config cache publication repeatedly superseded")


async def commit_config_writes(db: AsyncSession, load: CategoryLoader) -> None:
    """Commit SQL first, then synchronously publish latest shared configuration."""
    try:
        await db.commit()
    except BaseException:
        db.info.pop(_PENDING_CATEGORIES, None)
        raise
    categories = sorted(db.info.pop(_PENDING_CATEGORIES, ()))
    if not categories:
        return
    try:
        await _publish_committed_categories(categories, load)
    except Exception as exc:
        # SQL is already committed. The API must not claim success or roll back
        # committed data. Retrying the same config PUT resynchronizes the cache.
        logger.exception("Config committed, Redis synchronization failed: categories=%s", categories)
        raise APIError(
            SYSTEM_UPSTREAM_FAILURE, "配置已保存，但缓存同步失败，请重试", 503,
        ) from exc


async def invalidate_config_cache(*categories: str) -> None:
    """Invalidate after external SQL writes (migration/maintenance/test helpers only)."""
    if not categories:
        return
    try:
        await asyncio.wait_for(
            get_redis().delete(*(_CONFIG_CACHE_PREFIX + c for c in categories)),
            timeout=_REDIS_TIMEOUT_SECONDS,
        )
    except (RedisError, TimeoutError):
        logger.warning("Config cache invalidation failed; snapshots will expire", exc_info=True)


def _decode(raw: str, validate: CategoryValidator | None) -> CategoryValues | None:
    try:
        values = json.loads(raw)
        if not isinstance(values, dict) or any(is_secret_config_key(key) for key in values):
            return None
        if validate:
            validate(values)
        return values
    except (TypeError, ValueError, APIError):
        return None


async def read_config_categories(
    categories: list[str], load: CategoryLoader, *,
    validators: dict[str, CategoryValidator] | None = None,
) -> dict[str, CategoryValues]:
    """Atomic warm GET/MGET, otherwise one committed SQL snapshot.

    A partial hit never supplies part of a multi-domain operation. Claim the
    entire observed batch with CAS, load a single DB snapshot, and publish
    all entries atomically only while the same fill marker still owns them.
    """
    if not categories:
        return {}
    validators = validators or {}
    keys = [_CONFIG_CACHE_PREFIX + category for category in categories]
    marker: str | None = None
    try:
        redis = get_redis()
        if len(keys) == 1:
            raw_values = [await asyncio.wait_for(redis.get(keys[0]), timeout=_REDIS_TIMEOUT_SECONDS)]
        else:
            raw_values = await asyncio.wait_for(redis.mget(keys), timeout=_REDIS_TIMEOUT_SECONDS)
        cached = {}
        for category, raw in zip(categories, raw_values, strict=True):
            value = _decode(raw, validators.get(category)) if raw is not None else None
            if value is not None:
                cached[category] = value
        if len(cached) == len(categories):
            return cached
        first = raw_values[0]
        if isinstance(first, str) and first.startswith(_FILL_PREFIX) and all(
            raw == first for raw in raw_values
        ):
            marker = first
        elif not any(isinstance(raw, str) and raw.startswith(_WRITE_PREFIX) for raw in raw_values):
            # Never supersede a writer. For a partial hit, repair both domains
            # together or none; otherwise a later warm read can mix epochs.
            candidate = _FILL_PREFIX + uuid.uuid4().hex
            observed = [part for raw in raw_values for part in (("0", "") if raw is None else ("1", raw))]
            claimed = await asyncio.wait_for(
                redis.eval(_CLAIM_READ_BATCH, len(keys), *keys, candidate, _CACHE_TTL_SECONDS, *observed),
                timeout=_REDIS_TIMEOUT_SECONDS,
            )
            if claimed:
                marker = candidate
    except (RedisError, TimeoutError):
        logger.debug("Config cache read failed; falling back to PostgreSQL", exc_info=True)

    values = await load(categories)
    for category, validate in validators.items():
        validate(values[category])
    if marker is not None:
        try:
            await asyncio.wait_for(
                get_redis().eval(
                    _PUBLISH_IF_CURRENT, len(keys), *keys, marker,
                    *(_encode(values[category]) for category in categories),
                ),
                timeout=_REDIS_TIMEOUT_SECONDS,
            )
        except (RedisError, TimeoutError):
            logger.debug("Config cache publication failed", exc_info=True)
    return values


async def read_config_category(
    category: str, load: Callable[[], Awaitable[CategoryValues]], *,
    validate: CategoryValidator | None = None,
) -> CategoryValues:
    """Single-category convenience wrapper around the same shared cache path."""
    async def load_batch(_: list[str]) -> dict[str, CategoryValues]:
        return {category: await load()}

    values = await read_config_categories(
        [category], load_batch, validators={category: validate} if validate else None,
    )
    return values[category]
