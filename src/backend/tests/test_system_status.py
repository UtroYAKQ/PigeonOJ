"""服务器状态纯单元测试（不依赖 PG / Redis）：空快照与请求滑动窗口。"""
from __future__ import annotations

import pytest

from app.core import metrics
from app.core.metrics import record_request, request_window, uptime_seconds
from app.services.admin import SandboxService, SystemStatusService
from app.services.admin import system as system_module


@pytest.mark.no_db
async def test_system_status_empty_snapshot() -> None:
    """首轮采样前返回可渲染的空快照：sampler_ok=false、sampled_at=null。"""
    system_module._snapshot = None
    snapshot = await SystemStatusService(SandboxService()).snapshot()
    assert snapshot.meta.sampler_ok is False
    assert snapshot.meta.sampled_at is None
    assert snapshot.meta.app_version == "0.1.0"
    assert snapshot.requests.window_seconds == 300

    assert snapshot.judge.pending == 0
    assert uptime_seconds() >= 0


@pytest.mark.no_db
def test_request_window_counts_5xx() -> None:
    """中间件计数：窗口内累加总请求，5xx 单独累计。"""
    total_before, errors_before = request_window()
    record_request(200)
    record_request(503)
    total_after, errors_after = request_window()
    assert total_after >= total_before + 2
    assert errors_after >= errors_before + 1


@pytest.mark.no_db
def test_request_latency_window(monkeypatch):
    from collections import deque
    from types import SimpleNamespace

    clock = SimpleNamespace(monotonic=lambda: 0)
    monkeypatch.setattr(metrics, "time", clock)
    monkeypatch.setattr(metrics, "_buckets", deque())
    monkeypatch.setattr(metrics, "_latencies", deque())
    for ms in range(1, 101):
        record_request(200, ms)
    assert metrics.latency_window() == (50.5, 95, 99)
    clock.monotonic = lambda: 300
    assert request_window() == (0, 0)
    assert metrics.latency_window() == (None, None, None)