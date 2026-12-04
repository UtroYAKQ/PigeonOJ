"""进程内运行时指标：应用启动时刻与请求滑动窗口（零外部依赖、不落库）。

请求计数由 `RequestLoggingMiddleware` 每请求 O(1) 写入，供管理后台服务器状态页读取。
计数只在当前进程内有效（当前部署为单 uvicorn worker）；多 worker 时各进程独立，
页面展示的是「采样进程自身」的请求量，文档需同步说明。
"""
from __future__ import annotations

import time
from datetime import UTC, datetime

APP_VERSION = "0.1.0"
"""应用版本：与 FastAPI title 共用，避免两处硬编码漂移。"""

PROCESS_STARTED_AT = datetime.now(UTC)
"""进程启动时刻（模块导入即近似进程启动，用于运行时长展示）。"""

_WINDOW_SECONDS = 300
# 多留一个桶，避免跨分钟边界时把窗口边缘整分钟丢掉
_PRUNE_BUCKETS = _WINDOW_SECONDS // 60 + 1

# 分钟桶：minute_epoch → [总请求数, 5xx 数]
_buckets: dict[int, list[int]] = {}


def record_request(status_code: int) -> None:
    """记录一次请求（响应状态码），并按分钟桶清理过期数据。"""
    minute = int(time.time() // 60)
    bucket = _buckets.setdefault(minute, [0, 0])
    bucket[0] += 1
    if status_code >= 500:
        bucket[1] += 1
    cutoff = minute - _PRUNE_BUCKETS
    for key in [item for item in _buckets if item < cutoff]:
        _buckets.pop(key, None)


def request_window() -> tuple[int, int]:
    """近 5 分钟请求总数与 5xx 数。"""
    now_minute = int(time.time() // 60)
    start = now_minute - _WINDOW_SECONDS // 60
    total = 0
    errors = 0
    for minute, (requests, server_errors) in _buckets.items():
        if minute >= start:
            total += requests
            errors += server_errors
    return total, errors


def uptime_seconds() -> int:
    """进程运行时长（秒）。"""
    return max(0, int((datetime.now(UTC) - PROCESS_STARTED_AT).total_seconds()))