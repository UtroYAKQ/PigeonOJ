"""管理后台服务器状态：15s 采样，HTTP 只读共享或本地快照。

数据源：
- 宿主机 CPU / 内存 / 负载：`/proc`（容器共享宿主视角）
- 后端容器 CPU / 内存：cgroup v2
- 依赖健康：PostgreSQL `SELECT 1` / Redis `PING` / MinIO TCP，统一 2s 超时
- 判题节点：gRPC 网关实时注册表
- 提交队列：`submissions` 按 status 单条聚合
- 请求窗口：中间件进程内滑动计数（`app.core.metrics`）

采样在调度器或本地 all 模式的独立协程中执行；接口绝不现场探测——MinIO SDK 是同步实现，
放在请求路径会阻塞事件循环。
"""
from __future__ import annotations

import asyncio
import logging
import os
import socket
import time

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import host_metrics
from app.core.metrics import APP_VERSION, latency_window, request_window, uptime_seconds
from app.core.redis import get_redis, redis_get_model, redis_set_model
from app.core.metrics import shared_window
from app.enums import SubmissionStatus
from app.models.judge import Submission
from app.schemas.admin import (

    SystemDependencyOut,
    SystemJudgeOut,
    SystemMetaOut,
    SystemProcessOut,
    SystemRequestsOut,
    SystemServerOut,
    SystemServicesOut,
    SystemStatusOut,
)
from app.services.admin.sandbox import SandboxService
from app.settings.config import get_settings
from app.utils.datetime import ensure_utc, utcnow

logger = logging.getLogger(__name__)

_STATUS_KEY = "system:status"
_PROBE_TIMEOUT_SECONDS = 2.0
_REQUEST_WINDOW_SECONDS = 300


class _CpuBaseline:
    """上一次采样值：CPU 使用率必须由两次累计值差分得到。"""

    def __init__(self) -> None:
        self.host: host_metrics.HostCpuTimes | None = None
        self.host_at: float | None = None
        self.container: host_metrics.CgroupCpu | None = None
        self.container_at: float | None = None


_snapshot: SystemStatusOut | None = None
_baseline = _CpuBaseline()


def current_snapshot() -> SystemStatusOut | None:
    """当前采样快照（无则 None；仅同进程内可见）。"""
    return _snapshot


class SystemStatusService:
    """服务器状态视图：`collect()` 由采样协程调用，`snapshot()` 供 admin 端点读取。"""

    def __init__(self, sandbox: SandboxService) -> None:
        # 构造注入（组合根负责装配），不在方法体内自构协作者。
        self._sandbox = sandbox

    async def snapshot(self) -> SystemStatusOut:
        if get_settings().backend_role == "api":
            try:
                cached = await asyncio.wait_for(redis_get_model(_STATUS_KEY, SystemStatusOut), 2)
                return cached or self._empty_snapshot()
            except Exception:
                logger.exception("读取共享系统快照失败")
                return self._empty_snapshot()
        if _snapshot is not None:
            return _snapshot
        return self._empty_snapshot()

    async def collect(self, db: AsyncSession) -> SystemStatusOut:
        """执行一轮采样并覆盖进程内快照；单源失败只降级该分组，不抛给调用方。"""
        global _snapshot
        now = utcnow()
        degraded: list[str] = []

        # 在采样查询签出连接之前记录当前进程占用。网络探测不占用数据库连接。
        settings = get_settings()
        checked_out = db.get_bind().pool.checkedout()
        redis_status, minio = await asyncio.gather(self._probe_redis(), self._probe_minio())
        nodes_online, capacity, running_tasks, free_slots = await self._judge_counters(degraded)
        requests_total, server_errors = request_window()
        avg_ms, p95_ms, p99_ms = latency_window()
        if settings.backend_role == "scheduler":
            try:
                requests_total, server_errors, avg_ms, p95_ms, p99_ms = await asyncio.wait_for(
                    shared_window(), 2
                )
            except Exception:
                degraded.append("requests")
                logger.exception("读取 API 请求窗口失败")
        database = await self._probe_database(db)
        for name, dependency in (
            ("database", database),
            ("redis", redis_status),
            ("minio", minio),
        ):
            if dependency.status != "up":
                degraded.append(name)

        pending, judging, oldest_pending_seconds = await self._queue_summary(
            db, database.status == "up"
        )
        if database.status != "up":
            degraded.append("queue")


        host_cpu, host_cpu_available = self._sample_host_cpu()
        container_cpu = self._sample_container_cpu()
        memory = host_metrics.read_host_memory()
        load = host_metrics.read_loadavg()
        container_memory = host_metrics.read_cgroup_memory()
        rss, threads = host_metrics.read_process_usage()

        if not host_cpu_available:
            degraded.append("host.cpu")
        if memory is None:
            degraded.append("host.memory")
        if load is None:
            degraded.append("host.load")

        memory_used = None
        memory_percent = None
        memory_total = None
        if memory is not None:
            memory_total = memory.total_bytes
            memory_used = max(0, memory.total_bytes - memory.available_bytes)
            if memory.total_bytes:
                memory_percent = round(memory_used / memory.total_bytes * 100, 1)

        _snapshot = SystemStatusOut(
            server=SystemServerOut(
                cpu_percent=host_cpu,
                memory_used_bytes=memory_used,
                memory_total_bytes=memory_total,
                memory_percent=memory_percent,
                load_1=load[0] if load else None,
                load_5=load[1] if load else None,
                load_15=load[2] if load else None,
            ),
            process=SystemProcessOut(
                pid=os.getpid(),
                version=APP_VERSION,
                uptime_seconds=uptime_seconds(),
                container_cpu_percent=container_cpu,
                container_memory_bytes=(
                    container_memory.current_bytes if container_memory else None
                ),
                container_memory_limit_bytes=(
                    container_memory.limit_bytes if container_memory else None
                ),
                rss_bytes=rss,
                threads=threads,
                db_checked_out=checked_out,
                db_capacity=(
                    settings.db_pool_size + settings.db_max_overflow
                    if settings.db_pool_size > 0 and settings.db_max_overflow >= 0 else None
                ),
            ),
            services=SystemServicesOut(
                database=database,
                redis=redis_status,
                minio=minio,
            ),
            judge=SystemJudgeOut(
                nodes_online=nodes_online,
                capacity=capacity,
                running_tasks=running_tasks,
                free_slots=free_slots,
                pending=pending,
                judging=judging,
                oldest_pending_seconds=oldest_pending_seconds,
            ),
            requests=SystemRequestsOut(
                window_seconds=_REQUEST_WINDOW_SECONDS,
                total=requests_total,
                server_errors=server_errors,
                avg_ms=avg_ms,
                p95_ms=p95_ms,
                p99_ms=p99_ms,
            ),
            meta=SystemMetaOut(
                sampled_at=now.isoformat(),
                sampler_ok=True,
                environment=get_settings().environment,
                app_version=APP_VERSION,
                degraded_sources=degraded,
            ),
        )
        if settings.backend_role == "scheduler":
            await asyncio.wait_for(redis_set_model(_STATUS_KEY, _snapshot, 60), 2)
        return _snapshot

    # ---- 依赖探测 ----

    async def _probe_database(self, db: AsyncSession) -> SystemDependencyOut:
        started = time.perf_counter()
        try:
            await asyncio.wait_for(
                db.execute(text("SELECT 1")), timeout=_PROBE_TIMEOUT_SECONDS
            )
        except Exception:  # noqa: BLE001 - 探测失败只降级，不打断采样
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
            return SystemDependencyOut(status="down")
        return SystemDependencyOut(
            status="up", latency_ms=round((time.perf_counter() - started) * 1000, 1)
        )

    async def _probe_redis(self) -> SystemDependencyOut:
        started = time.perf_counter()
        try:
            await asyncio.wait_for(
                get_redis().ping(), timeout=_PROBE_TIMEOUT_SECONDS
            )
        except Exception:  # noqa: BLE001
            return SystemDependencyOut(status="down")
        return SystemDependencyOut(
            status="up", latency_ms=round((time.perf_counter() - started) * 1000, 1)
        )

    async def _probe_minio(self) -> SystemDependencyOut:
        started = time.perf_counter()

        def _tcp_reachable() -> bool:
            """TCP 探活而非 SDK 调用：bucket_exists 的 urllib3 超时不可控，
            服务不可达时会在 asyncio.to_thread 线程池里长期挂住（每轮采样累积）。
            socket 自带超时，线程必然在探测窗口内退出。"""
            endpoint = (
                get_settings()
                .minio_endpoint.removeprefix("http://")
                .removeprefix("https://")
            )
            host, separator, port_text = endpoint.rpartition(":")
            if not separator:
                host, port = endpoint, 9000
            else:
                try:
                    port = int(port_text)
                except ValueError:
                    return False
            with socket.create_connection((host, port), timeout=_PROBE_TIMEOUT_SECONDS):
                return True

        try:
            reachable = await asyncio.wait_for(
                asyncio.to_thread(_tcp_reachable), timeout=_PROBE_TIMEOUT_SECONDS
            )
        except Exception:  # noqa: BLE001 - 网络不可达 / 地址非法均视为不可用
            return SystemDependencyOut(status="down")
        if not reachable:
            return SystemDependencyOut(status="down")
        return SystemDependencyOut(
            status="up", latency_ms=round((time.perf_counter() - started) * 1000, 1)
        )

    # ---- 队列 / 节点 ----

    async def _queue_summary(
        self, db: AsyncSession, database_up: bool
    ) -> tuple[int, int, int | None]:
        if not database_up:
            return 0, 0, None
        try:
            rows = await db.execute(
                select(Submission.status, func.count(), func.min(Submission.created_at))
                .where(
                    Submission.status.in_(
                        [
                            SubmissionStatus.PENDING.value,
                            SubmissionStatus.JUDGING.value,
                        ]
                    )
                )
                .group_by(Submission.status)
            )
            counts = {}
            oldest = None
            for status, count, created_at in rows:
                counts[status] = int(count)
                if status == SubmissionStatus.PENDING.value:
                    oldest = created_at
        except Exception:  # noqa: BLE001 - 聚合失败只影响队列卡片
            logger.exception("提交队列聚合失败")
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
            return 0, 0, None
        pending = counts.get(SubmissionStatus.PENDING.value, 0)
        judging = counts.get(SubmissionStatus.JUDGING.value, 0)
        oldest_seconds = None
        if oldest is not None:
            oldest_seconds = max(0, int((utcnow() - ensure_utc(oldest)).total_seconds()))
        return pending, judging, oldest_seconds

    async def _judge_counters(self, degraded: list[str]) -> tuple[int, int, int, int]:
        try:
            nodes = await self._sandbox.list_nodes(strict=True)
        except Exception:
            logger.exception("判题节点快照读取失败")
            degraded.append("judge")
            nodes = []
        capacity = sum(node.capacity for node in nodes)
        running = sum(node.running_tasks for node in nodes)
        return len(nodes), capacity, running, max(0, capacity - running)

    # ---- 资源差分 ----

    def _sample_host_cpu(self) -> tuple[float | None, bool]:
        """返回（使用率, 数据源是否可用）；首次采样无基线不算降级。"""
        current = host_metrics.read_host_cpu_times()
        now = time.monotonic()
        previous = _baseline.host
        previous_at = _baseline.host_at
        _baseline.host = current
        _baseline.host_at = now
        if current is None:
            return None, False
        if previous is None or previous_at is None:
            return None, True
        elapsed = now - previous_at
        total_delta = current.total - previous.total
        idle_delta = current.idle - previous.idle
        if elapsed <= 0 or total_delta <= 0:
            return None, True
        percent = (1 - idle_delta / total_delta) * 100
        return round(max(0.0, min(100.0, percent)), 1), True

    def _sample_container_cpu(self) -> float | None:
        current = host_metrics.read_cgroup_cpu()
        now = time.monotonic()
        previous = _baseline.container
        previous_at = _baseline.container_at
        _baseline.container = current
        _baseline.container_at = now
        if current is None or previous is None or previous_at is None:
            return None
        elapsed = now - previous_at
        usage_delta = current.usage_usec - previous.usage_usec
        if elapsed <= 0 or usage_delta < 0:
            return None
        cores = max(0.01, current.quota_cores)
        percent = usage_delta / (elapsed * 1_000_000) / cores * 100
        return round(max(0.0, percent), 1)

    # ---- 空快照 ----

    def _empty_snapshot(self) -> SystemStatusOut:
        unavailable = SystemDependencyOut(status="down")
        return SystemStatusOut(
            server=SystemServerOut(),
            process=SystemProcessOut(
                pid=os.getpid(),
                version=APP_VERSION,
                uptime_seconds=uptime_seconds(),
            ),
            services=SystemServicesOut(
                database=unavailable,
                redis=unavailable,
                minio=unavailable,
            ),
            judge=SystemJudgeOut(
                nodes_online=0,
                capacity=0,
                running_tasks=0,
                free_slots=0,
                pending=0,
                judging=0,
            ),
            requests=SystemRequestsOut(
                window_seconds=_REQUEST_WINDOW_SECONDS,
                total=0,
                server_errors=0,
            ),
            meta=SystemMetaOut(
                sampled_at=None,
                sampler_ok=False,
                environment=get_settings().environment,
                app_version=APP_VERSION,
            ),
        )