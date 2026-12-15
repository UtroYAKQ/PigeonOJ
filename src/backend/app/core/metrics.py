"""请求在各 API 进程内按秒计数，分进程部署定期覆盖 Redis 副本供调度器合并。"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil

from app.core.redis import get_redis

APP_VERSION = "0.1.0"
"""应用版本：与 FastAPI title 共用，避免两处硬编码漂移。"""

PROCESS_STARTED_AT = datetime.now(UTC)
"""进程启动时刻（模块导入即近似进程启动，用于运行时长展示）。"""

_WINDOW_SECONDS = 300
_WORKER_PREFIX = "system:requests:"


# 以秒聚合计数；延迟样本限制内存，排序仅由后台采样器执行。
@dataclass
class _Bucket:
    second: int
    total: int = 0
    errors: int = 0


_buckets: deque[_Bucket] = deque(maxlen=_WINDOW_SECONDS)
_latencies: deque[tuple[float, int]] = deque(maxlen=10_000)


def record_request(status_code: int, duration_ms: int = 0) -> None:
    timestamp = time.monotonic()
    now = int(timestamp)
    if not _buckets or _buckets[-1].second != now:
        _buckets.append(_Bucket(now))
    bucket = _buckets[-1]
    bucket.total += 1
    bucket.errors += int(status_code >= 500)
    _latencies.append((timestamp, duration_ms))


def request_window() -> tuple[int, int]:
    """近 5 分钟请求总数与 5xx 数。"""
    cutoff = int(time.monotonic()) - _WINDOW_SECONDS
    total = errors = 0
    for bucket in _buckets:
        if bucket.second > cutoff:
            total += bucket.total
            errors += bucket.errors
    return total, errors


def latency_window() -> tuple[float | None, int | None, int | None]:
    """窗口内最近一万次请求的平均耗时与最近秩 P95、P99，单位毫秒。"""
    cutoff = int(time.monotonic()) - _WINDOW_SECONDS
    return _summarize([ms for second, ms in _latencies if int(second) > cutoff])


def _summarize(values: list[int]) -> tuple[float | None, int | None, int | None]:
    values.sort()
    n = len(values)
    if not n:
        return None, None, None
    return round(sum(values) / n, 1), values[ceil(n * 0.95) - 1], values[ceil(n * 0.99) - 1]


def uptime_seconds() -> int:
    """进程运行时长（秒）。"""
    return max(0, int((datetime.now(UTC) - PROCESS_STARTED_AT).total_seconds()))


async def publish_window(worker: str) -> None:
    # 转为 Unix 秒以便跨进程比较；覆盖式写入可安全重试，旧进程保留一个窗口。
    offset = time.time() - time.monotonic()
    payload = {
        "buckets": [(int(b.second + offset), b.total, b.errors) for b in _buckets],
        "samples": [(second + offset, ms) for second, ms in _latencies],
    }
    await get_redis().set(_WORKER_PREFIX + worker, json.dumps(payload), ex=_WINDOW_SECONDS)


async def publish_loop() -> None:
    worker = uuid.uuid4().hex
    while True:
        try:
            await asyncio.wait_for(publish_window(worker), 2)
        except Exception:
            logging.getLogger(__name__).exception("同步 API 请求窗口失败")
        await asyncio.sleep(5)


async def shared_window() -> tuple[int, int, float | None, int | None, int | None]:
    redis = get_redis()
    keys = {key async for key in redis.scan_iter(match=_WORKER_PREFIX + "*", count=100)}
    cutoff = int(time.time()) - _WINDOW_SECONDS
    total = errors = 0
    samples = []
    windows = await redis.mget(sorted(keys)) if keys else []
    for raw in windows:
        if raw is None:
            continue
        window = json.loads(raw)
        for second, count, failed in window["buckets"]:
            if second > cutoff:
                total += count
                errors += failed
        samples.extend(pair for pair in window["samples"] if int(pair[0]) > cutoff)
    samples.sort(key=lambda pair: pair[0])
    return total, errors, *_summarize([ms for _, ms in samples[-10_000:]])
