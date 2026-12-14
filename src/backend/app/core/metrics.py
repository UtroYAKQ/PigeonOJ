"""进程内运行时指标：应用启动时刻与请求滑动窗口（零外部依赖、不落库）。

请求计数由 `RequestLoggingMiddleware` 每请求 O(1) 写入，供管理后台服务器状态页读取。
计数只在当前进程内有效（当前部署为单 uvicorn worker）；多 worker 时各进程独立，
页面展示的是「采样进程自身」的请求量，文档需同步说明。
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from math import ceil

APP_VERSION = "0.1.0"
"""应用版本：与 FastAPI title 共用，避免两处硬编码漂移。"""

PROCESS_STARTED_AT = datetime.now(UTC)
"""进程启动时刻（模块导入即近似进程启动，用于运行时长展示）。"""

_WINDOW_SECONDS = 300


# 以秒聚合计数；延迟样本限制内存，排序仅由后台采样器执行。
@dataclass
class _Bucket:
    second: int
    total: int = 0
    errors: int = 0


_buckets: deque[_Bucket] = deque(maxlen=_WINDOW_SECONDS)
_latencies: deque[tuple[int, int]] = deque(maxlen=10_000)


def record_request(status_code: int, duration_ms: int = 0) -> None:
    now = int(time.monotonic())
    if not _buckets or _buckets[-1].second != now:
        _buckets.append(_Bucket(now))
    bucket = _buckets[-1]
    bucket.total += 1
    bucket.errors += int(status_code >= 500)
    _latencies.append((now, duration_ms))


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
    values = sorted(ms for second, ms in _latencies if second > cutoff)
    n = len(values)
    if not n:
        return None, None, None
    return round(sum(values) / n, 1), values[ceil(n * 0.95) - 1], values[ceil(n * 0.99) - 1]


def uptime_seconds() -> int:
    """进程运行时长（秒）。"""
    return max(0, int((datetime.now(UTC) - PROCESS_STARTED_AT).total_seconds()))