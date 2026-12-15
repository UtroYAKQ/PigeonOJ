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


async def test_shared_status_and_worker_expiry(monkeypatch):
    from collections import deque
    from app.core.database import SessionLocal
    from app.core.redis import get_redis
    from app.settings.config import get_settings

    for worker, status, duration in [("a", 200, 10), ("b", 503, 30)]:
        monkeypatch.setattr(metrics, "_buckets", deque())
        monkeypatch.setattr(metrics, "_latencies", deque())
        record_request(status, duration)
        await metrics.publish_window(worker)
        await metrics.publish_window(worker)
    assert await metrics.shared_window() == (2, 1, 20.0, 30, 30)
    service = SystemStatusService(SandboxService())
    settings = get_settings()
    monkeypatch.setattr(settings, "backend_role", "scheduler")
    monkeypatch.setattr(system_module, "_snapshot", None)

    async def nodes(*, strict):
        return []

    monkeypatch.setattr(service._sandbox, "list_nodes", nodes)
    async with SessionLocal() as db:
        snapshot = await service.collect(db)
    monkeypatch.setattr(settings, "backend_role", "api")
    system_module._snapshot = None
    assert (await service.snapshot()).requests.total == snapshot.requests.total == 2
    assert 0 < await get_redis().ttl("system:status") <= 60
    monkeypatch.setattr(metrics, "time", type("Clock", (), {"time": lambda: 10**11}))
    assert await metrics.shared_window() == (0, 0, None, None, None)


@pytest.mark.no_db
async def test_api_lifespan_only_starts_http_tasks(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    from app.core import init_app
    from app.rpc import judge_gateway
    from app.settings.config import get_settings

    monkeypatch.setattr(get_settings(), "backend_role", "api")
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def publisher():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    monkeypatch.setattr(metrics, "publish_loop", publisher)
    forbidden = AsyncMock(side_effect=AssertionError("API 启动了后台任务"))
    monkeypatch.setattr(judge_gateway, "start_grpc_server", forbidden)
    monkeypatch.setattr(judge_gateway, "maintenance_loop", forbidden)
    monkeypatch.setattr(init_app, "contest_transition_loop", forbidden)
    monkeypatch.setattr(init_app, "system_status_loop", forbidden)
    monkeypatch.setattr("app.services.storage_maintenance.storage_maintenance_loop", forbidden)
    async with init_app.lifespan(None):
        await asyncio.wait_for(started.wait(), 2)
    assert stopped.is_set()
    forbidden.assert_not_called()


@pytest.mark.no_db
def test_split_settings_require_separate_token():
    import secrets
    from pydantic import ValidationError
    from app.settings.config import Settings

    token = secrets.token_hex(32)
    for invalid in ("", token):
        with pytest.raises(ValidationError, match="JUDGE_INTERNAL_TOKEN"):
            Settings(backend_role="gateway", judge_gateway_tokens=token, judge_internal_token=invalid)
    with pytest.raises(ValidationError, match="JUDGE_INTERNAL_TARGET"):
        Settings(backend_role="api", judge_internal_token=secrets.token_hex(32),
                 judge_internal_target="")
