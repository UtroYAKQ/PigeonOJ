"""gRPC 判题网关：远程 Judge 节点的注册、派发与结果回收。

- 节点主动出站连接 Connect() 双向流（穿 NAT）；首条消息 Register 携带令牌认证。
- 注册表 REGISTRY 保存每节点的下行队列（asyncio.Queue）与 in-flight 集合；
  心跳桥接写 Redis sandbox:node:<id>，管理后台沙箱状态页自动可见。
- dispatch：负载最低节点优先；判题作业经 build_job_bundle 构建后推入该节点队列，
  用户自测经 dispatch_run_code 挂 pending Future 等待节点沿流回传。
- 断线/维护循环回收：in-flight 与超时未完成的提交重置 pending 并重派；自测请求即时置错。
- 派发统计：active_judge_count（原 dispatcher 模块并入本文件）。
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import re
import time
import uuid
from datetime import datetime, timedelta, timezone

import grpc
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import SubmissionStatus
from app.models.judge import Submission
from app.schemas.admin import SandboxNodeOut
from app.settings.config import get_settings
from app.rpc import judge_jobs as jobs
from app.rpc.gen import judge_pb2, judge_pb2_grpc
from app.core.database import SessionLocal
from app.core.redis import (
    JUDGE_ATTEMPTS_KEY_PREFIX,
    JUDGE_REQUEUE_KEY_PREFIX,
    SANDBOX_NODE_KEY_PREFIX,
    get_redis,
)
from app.core.storage import get_storage

logger = logging.getLogger(__name__)

_HEARTBEAT_TTL_SECONDS = 30
_PENDING_RESCAN_SECONDS = 30
_JUDGING_STALE_SECONDS = 5 * 60
# 用户自测整链路兜底超时（> 节点侧编译+运行最大预算；到期未回传视为节点故障）
_RUN_TIMEOUT_SECONDS = 120
# 心跳指标钳制边界（节点上报 0-100 百分比，越界值写 Redis 前收敛）
_METRIC_PERCENT_MIN = 0
_METRIC_PERCENT_MAX = 100

# FetchProblemData 的认证 metadata 键（与判题节点 daemon 约定一致）
_NODE_TOKEN_METADATA_KEY = "x-node-token"
_NODE_ID_METADATA_KEY = "x-node-id"
# node_id 参与 Redis key / 注册表 key / 日志，只允许单段短标识
_NODE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_NODE_NAME_MAX = 128
# 心跳状态值（写 Redis 供管理后台沙箱页展示）
_NODE_STATUS_ONLINE = "online"
_CHANNEL_GATEWAY = "gateway"
# 维护循环重派互斥锁键前缀（docs/operations.md Redis 约定）
# 重派锁 TTL：派发成功后在途保护（与 judging 判死阈值一致，防长作业被频繁重置）；
# 派发失败仅保留 1s 冷却：容量释放 / 回滚后立即重试，不冻结积压
_REQUEUE_LOCK_TTL_SECONDS = _JUDGING_STALE_SECONDS
_REQUEUE_RETRY_TTL_SECONDS = 1
# 回收重派次数上限（断线 / judging 超时）；超过转 system_error（契约「超过阈值转 system_error」）
_MAX_REQUEUE_ATTEMPTS = 3
_ATTEMPT_TTL_SECONDS = 3600
# 巡检单轮扫描上限：积压超大时避免全量载入（每轮处理一批，剩余下一轮消化）
_MAINTENANCE_SCAN_LIMIT = 200
# FetchProblemData 单片上限（同一 path 连续多片，节点按序追加）
_FILE_CHUNK_BYTES = 1024 * 1024
# 同时拉取数据包的最大流数：每路峰值 ≈1MB，防止多节点同时拉取放大内存
_FETCH_DATA_CONCURRENCY = 4
_FETCH_DATA_SEMAPHORE = asyncio.Semaphore(_FETCH_DATA_CONCURRENCY)
# 结果落库与上行泵解耦：结果校验通过即释放节点容量，落库在后台受控并发执行。
# 避免单条结果（含榜单/计数/缓存失效）阻塞同节点后续结果与心跳。
_RESULT_APPLY_CONCURRENCY = 4
_RESULT_APPLY_SEMAPHORE = asyncio.Semaphore(_RESULT_APPLY_CONCURRENCY)
_RESULT_APPLY_TASKS: set[asyncio.Task] = set()
# 与判题节点 daemon._GRPC_MAX_MESSAGE_BYTES 对齐（测试点 ≤8MB，默认输出 5MB×N）
_GRPC_MAX_MESSAGE_BYTES = 128 * 1024 * 1024
_GRPC_SERVER_OPTIONS = (
    ("grpc.max_send_message_length", _GRPC_MAX_MESSAGE_BYTES),
    ("grpc.max_receive_message_length", _GRPC_MAX_MESSAGE_BYTES),
)

# 节点注册/重连踢醒事件：巡检循环立即消化积压，免等扫描周期
# （断线→重连后积压提交秒级重派，修复「节点上线了题还在排队」）
_MAINTENANCE_KICK = asyncio.Event()


def notify_capacity_released() -> None:
    """节点腾出执行容量（判题 / 自测完成）后踢醒巡检立即派发 pending。

    修复「节点已空闲但积压提交仍要等巡检周期」：派发是事件驱动的，容量
    释放即消化积压，巡检周期只作兜底。
    """
    _MAINTENANCE_KICK.set()


def _schedule_kick(delay: float = 1.0) -> None:
    """安排一次延迟踢醒：派发失败 / 认领回滚后不必等 30s 巡检周期。

    失败路径可能高频出现（容量竞争），因此只安排轻量回调、不做全局去重：
    每次回调仅 set 一个 Event，代价可忽略；去重用的全局标志反而会在事件
    循环切换（测试）时残留，导致后续踢醒永久失效。
    """
    try:
        asyncio.get_running_loop().call_later(delay, _MAINTENANCE_KICK.set)
    except RuntimeError:
        return


async def active_judge_count() -> int:
    """全平台正在执行的任务数（提交判题 + 用户自测；提交并发上限 4002 依据）。"""
    return sum(len(conn.inflight) + len(conn.pending_runs) for conn in _live_nodes())


def _live_nodes() -> list[NodeConnection]:
    """参与派发与并发统计的节点：注册表中有连接且上行流近期有消息。

    防僵尸连接：上行泵死亡或节点 hang 死时心跳停流，若仅凭注册表派发，
    任务会派给永远回不来结果的节点；判活阈值与心跳 Redis TTL（管理页可见性）对齐。
    """
    return [conn for conn in REGISTRY.list_nodes() if not conn.is_stale()]


def _available_nodes(nodes: list[NodeConnection] | None = None) -> list[NodeConnection]:
    """未满 capacity 的活节点（背压：不把作业堆进节点 semaphore 队列）。"""
    pool = nodes if nodes is not None else _live_nodes()
    return [conn for conn in pool if conn.task_count < conn.capacity]


def has_judge_capacity(max_concurrent: int) -> bool:
    """全局判题并发门：活节点 in-flight 之和达到上限即拒绝新提交。

    无在线节点时返回 True：提交保持 pending，由节点上线 / 重连踢醒派发，
    与现有「无节点不拒单」行为一致（docs/contracts.md §10.9）。
    """
    nodes = _live_nodes()
    if not nodes:
        return True
    return sum(conn.task_count for conn in nodes) < max(1, max_concurrent)


def _iter_rpc_chunks(path: str, content: bytes):
    if not content:
        yield judge_pb2.FileChunk(path=path, content=b"")
        return
    for offset in range(0, len(content), _FILE_CHUNK_BYTES):
        yield judge_pb2.FileChunk(path=path, content=content[offset:offset + _FILE_CHUNK_BYTES])


class GatewayUnavailableError(RuntimeError):
    """无在线判题节点 / 节点在作业派发后断线。"""


class GatewayBusyError(RuntimeError):
    """全局执行并发上限已达。"""


class GatewayTimeoutError(RuntimeError):
    """自测任务超时未回传（节点侧无响应）。"""


class NodeConnection:
    def __init__(self, node_id: str, name: str, capacity: int, version: str, supports_spj: bool = False,
                 supports_sqlite: bool = False, supports_php83: bool = False) -> None:
        self.node_id = node_id
        self.name = name or node_id
        self.capacity = max(1, capacity)
        self.version = version
        # 节点能力位：true = 支持编译并运行 SPJ 特判程序（Register.supports_spj）
        self.supports_spj = supports_spj
        self.supports_sqlite = supports_sqlite
        self.supports_php83 = supports_php83
        self.outbox: asyncio.Queue[judge_pb2.ServerMessage | None] = asyncio.Queue()
        # 正式判题 in-flight（submission_id 字符串）；自测任务另有 pending_runs，不与提交混用命名空间
        self.inflight: set[str] = set()
        # in-flight 作业的题目归属：submission_id → (problem_id, data_version)，供数据拉取白名单校验
        self.inflight_meta: dict[str, tuple[str, str]] = {}
        # 本次作业下发的测试点集合：submission_id → {test_case_id}，回传结果不得超出
        self.inflight_cases: dict[str, frozenset[str]] = {}
        # 本次派发令牌：submission_id → dispatch_token，结果回传必须匹配
        self.inflight_tokens: dict[str, str] = {}
        # 自测 pending：request_id → Future；节点断线时统一置错
        self.pending_runs: dict[str, asyncio.Future] = {}
        # 节点宿主指标（心跳上报；未上报前为 0）
        self.cpu_usage = 0
        self.memory_usage = 0
        # 最近一次收到上行消息的时刻（monotonic 秒 + UTC 墙钟）：判活与管理页 last_heartbeat_at 依据
        self.last_seen = time.monotonic()
        self.last_seen_at = datetime.now(timezone.utc)

    def supports_language(self, language: str) -> bool:
        if language == "sqlite":
            return self.supports_sqlite
        if language == "php8.3":
            return self.supports_php83
        return True  # Baseline runtimes supported by legacy nodes.

    def touch(self) -> None:
        """收到任一上行消息（心跳 / 判题结果 / 自测结果）时刷新活跃时刻。"""
        self.last_seen = time.monotonic()
        self.last_seen_at = datetime.now(timezone.utc)

    def is_stale(self) -> bool:
        """连续 max(2×心跳间隔, 心跳 TTL) 未收到上行消息 → 判为僵死，不参与派发。"""
        interval = max(1, get_settings().judge_heartbeat_interval_seconds)
        return (time.monotonic() - self.last_seen) > max(_HEARTBEAT_TTL_SECONDS, 2 * interval)

    @property
    def task_count(self) -> int:
        """节点当前承担的任务数（判题 + 自测），负载均衡与并发统计共用。"""
        return len(self.inflight) + len(self.pending_runs)

    @property
    def load(self) -> float:
        return round(min(1.0, self.task_count / self.capacity), 3)

    def to_payload(self) -> SandboxNodeOut:
        """节点热状态 → 管理端契约模型（键以 SandboxNodeOut 为唯一来源）。"""
        return SandboxNodeOut(
            id=self.node_id,
            name=self.name,
            status=_NODE_STATUS_ONLINE,
            channel=_CHANNEL_GATEWAY,
            load=self.load,
            cpu_usage=self.cpu_usage,
            memory_usage=self.memory_usage,
            running_tasks=self.task_count,
            capacity=self.capacity,
            version=self.version,
            # 显式 UTC（aware），序列化带 +00:00 偏移；前端 formatDateTime 直接解析。
            # 取真实最近活跃时刻，而非写入瞬间的 now（否则管理页永远显示"刚刚"）
            last_heartbeat_at=self.last_seen_at.isoformat(),
        )


class GatewayRegistry:
    """连接注册表：仅在网关事件循环内访问。"""

    def __init__(self) -> None:
        self._connections: dict[str, NodeConnection] = {}

    def register(self, conn: NodeConnection) -> None:
        old = self._connections.get(conn.node_id)
        if old is not None and old is not conn:
            # 同 ID 重连：踢掉旧流（其 inflight 移交新连接后立即清空）——
            # 旧连接的生成器可能长时间悬挂在半开 TCP 的 yield 上，若不清空，
            # 其迟到 finally 会经 unregister 拿到这批 ID，把新连接正在判的提交重置回 pending
            conn.inflight |= old.inflight
            conn.inflight_meta.update(old.inflight_meta)
            conn.inflight_cases.update(old.inflight_cases)
            conn.inflight_tokens.update(old.inflight_tokens)
            old.inflight.clear()
            old.inflight_meta.clear()
            old.inflight_cases.clear()
            old.inflight_tokens.clear()
            try:
                old.outbox.put_nowait(None)
            except Exception:  # noqa: BLE001
                pass
        self._connections[conn.node_id] = conn

    def unregister(self, conn: NodeConnection) -> set[str]:
        """注销并返回需要回收的 in-flight 提交 ID。

        仅当 conn 仍是该 ID 的注册连接时才回收：同 ID 重连后，旧（僵尸）连接的
        迟到清理必须视为空——in-flight 已移交新连接，重置/删心跳都会破坏新连接的在途作业。
        """
        if self._connections.get(conn.node_id) is conn:
            self._connections.pop(conn.node_id, None)
            return conn.inflight
        return set()

    def get(self, node_id: str) -> NodeConnection | None:
        return self._connections.get(node_id)

    def drop_inflight(self, submission_ids: set[str]) -> None:
        """从所有连接移除已重置 / 判死的提交。

        半开连接重连时 register 会移交旧 in-flight；若提交已被 maintenance 超时重派，
        必须先从旧连接摘除，否则旧执行者的迟到结果会被当成当前派发接受。
        """
        if not submission_ids:
            return
        for conn in self._connections.values():
            conn.inflight -= submission_ids
            for sid in submission_ids:
                conn.inflight_meta.pop(sid, None)
                conn.inflight_cases.pop(sid, None)
                conn.inflight_tokens.pop(sid, None)

    def list_nodes(self) -> list[NodeConnection]:
        return list(self._connections.values())

    async def redis_heartbeat(self, conn: NodeConnection) -> None:
        await get_redis().set(
            f"{SANDBOX_NODE_KEY_PREFIX}{conn.node_id}",
            json.dumps(conn.to_payload().model_dump(mode="json"), ensure_ascii=False),
            ex=_HEARTBEAT_TTL_SECONDS,
        )

    async def remove_heartbeat(self, node_id: str) -> None:
        await get_redis().delete(f"{SANDBOX_NODE_KEY_PREFIX}{node_id}")


REGISTRY = GatewayRegistry()


def _token_ok(token: str) -> bool:
    return bool(get_settings().gateway_tokens) and token in get_settings().gateway_tokens


def _fetch_allowed(conn: NodeConnection, problem_id: str, data_version: str) -> bool:
    """数据拉取白名单：只能拉本节点在途作业对应的题目/版本。"""
    for pid, version in conn.inflight_meta.values():
        if pid != problem_id:
            continue
        if not data_version or version == data_version:
            return True
    return False


def _warn_plaintext_bind(host: str) -> None:
    """公网/全接口绑定 + 明文 gRPC 时告警（TLS 通常由前置代理终结）。"""
    if host in ("", "0.0.0.0", "::", "[::]"):
        logger.warning(
            "判题网关监听 %s 且未启用 TLS；公网部署请由前置代理终结 TLS 或限制内网访问", host or "*"
        )
        return
    try:
        if ipaddress.ip_address(host).is_global:
            logger.warning(
                "判题网关绑定公网地址 %s 且未启用 TLS：令牌/用户代码/测试点将明文传输", host
            )
    except ValueError:
        pass


def _to_pb_limits(limits: jobs.ResourceLimits) -> judge_pb2.ResourceLimits:
    """ResourceLimits（进程内 dataclass）→ judge_pb2.ResourceLimits（字段一一对应）。"""
    return judge_pb2.ResourceLimits(
        time_limit_ms=limits.time_limit_ms,
        memory_limit_mb=limits.memory_limit_mb,
        output_limit_kb=limits.output_limit_kb,
        process_limit=limits.process_limit,
        cpu_cores=limits.cpu_cores,
        disk_quota_mb=limits.disk_quota_mb,
    )


# 节点回传状态必须是契约枚举；数值做非负 + 硬上限，防止非法值写坏 DB（String(24) / int4）
_VALID_SUBMISSION_STATUSES = frozenset(item.value for item in SubmissionStatus)
_MAX_REPORTED_TIME_MS = 24 * 60 * 60 * 1000
_MAX_REPORTED_MEMORY_KB = 16 * 1024 * 1024


def _clamp_reported(value: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, min(number, maximum))


def _to_outcome(
    result: judge_pb2.JudgeResult,
    *,
    allowed_case_ids: frozenset[str] | None = None,
) -> jobs.JudgeOutcome:
    """proto 回传消息 → 落库入参。

    节点回传字段不可全信：status 必须命中契约枚举；耗时/内存做非负与硬上限；
    test_case_id 必须属于本次下发的作业（allowed_case_ids）。任何越界/非法输入
    都把整体判成 system_error，避免污染提交详情、统计与榜单。
    """
    status = result.status
    invalid = status not in _VALID_SUBMISSION_STATUSES
    if invalid:
        status = SubmissionStatus.SYSTEM_ERROR.value
    cases: list[jobs.CaseOutcome] = []
    seen: set[str] = set()
    for case in result.cases:
        cid = case.test_case_id
        if allowed_case_ids is not None and cid not in allowed_case_ids:
            invalid = True
            continue
        if cid in seen:
            invalid = True
            continue
        seen.add(cid)
        case_status = case.status
        if case_status not in _VALID_SUBMISSION_STATUSES:
            case_status = SubmissionStatus.SYSTEM_ERROR.value
            invalid = True
        cases.append(jobs.CaseOutcome(
            test_case_id=cid,
            status=case_status,
            time_used_ms=_clamp_reported(case.time_used_ms, _MAX_REPORTED_TIME_MS),
            memory_used_kb=(
                _clamp_reported(case.memory_used_kb, _MAX_REPORTED_MEMORY_KB) or None
            ),
            output=b"",  # 运行输出不落库/不回传（节点侧亦不再随 JudgeResult 携带）
            message=case.message or None,
            sqlite_standard=case.sqlite_standard,
        ))
    if result.cases and not cases:
        invalid = True
    return jobs.JudgeOutcome(
        submission_id=result.submission_id,
        status=(
            SubmissionStatus.SYSTEM_ERROR.value if invalid else status
        ),
        time_used_ms=_clamp_reported(result.time_used_ms, _MAX_REPORTED_TIME_MS),
        memory_used_kb=(
            _clamp_reported(result.memory_used_kb, _MAX_REPORTED_MEMORY_KB) or None
        ),
        error_message=result.error_message or None,
        cases=tuple(cases),
        dispatch_token=result.dispatch_token,
        expected_case_count=len(allowed_case_ids) if allowed_case_ids is not None else None,
    )


def _drop_inflight(conn: NodeConnection, sid: str) -> None:
    """摘除单条在途簿记并通知巡检：容量立即释放。"""
    conn.inflight.discard(sid)
    conn.inflight_meta.pop(sid, None)
    conn.inflight_cases.pop(sid, None)
    conn.inflight_tokens.pop(sid, None)
    notify_capacity_released()


def _consume_inflight(result: judge_pb2.JudgeResult, conn: NodeConnection) -> frozenset[str] | None:
    """校验结果归属与派发令牌；通过后立即摘除 in-flight 并释放容量。

    返回本次允许的测试点集合（可能为空集）；None 表示非法 / 迟到结果，已忽略。
    容量释放在落库之前完成，避免结果事务阻塞同节点心跳与后续派发。
    """
    sid = result.submission_id
    if sid not in conn.inflight:
        logger.warning("忽略非本节点在途的判题结果 submission=%s node=%s", sid, conn.node_id)
        return None
    allowed = conn.inflight_cases.get(sid)
    if allowed is None:
        # 正常路径必然由 send_job 登记；缺失说明状态不一致，丢弃且释放容量避免卡死
        logger.warning("忽略缺少在途测试点登记的判题结果 submission=%s node=%s", sid, conn.node_id)
        _drop_inflight(conn, sid)
        return None
    expected = conn.inflight_tokens.get(sid)
    if expected is None or expected != result.dispatch_token:
        # 旧执行者迟到结果：令牌已被重新派发覆盖，丢弃并释放本连接占用
        logger.warning("忽略派发令牌不匹配的判题结果 submission=%s node=%s", sid, conn.node_id)
        _drop_inflight(conn, sid)
        return None
    _drop_inflight(conn, sid)
    return allowed


async def _apply_result(outcome: jobs.JudgeOutcome) -> None:
    """后台落库：失败时把提交重置为 pending，避免等 5min 判死重派。"""
    async with _RESULT_APPLY_SEMAPHORE:
        try:
            async with SessionLocal() as db:
                applied = await jobs.apply_job_result(
                    db, outcome, storage=get_storage(), defer_frozen_rebuild=True
                )
                if not applied:
                    logger.warning("忽略过期判题结果 submission=%s", outcome.submission_id)
        except Exception:  # noqa: BLE001 - 落库失败不能吞掉提交
            logger.exception("判题结果落库失败 submission=%s，重置为 pending", outcome.submission_id)
            try:
                await _reset_to_pending(
                    {outcome.submission_id}, reason="apply result failed", release_dispatch_lock=True
                )
            except Exception:  # noqa: BLE001 - 重置失败留给判死巡检兜底
                logger.exception("结果落库失败后重置 pending 失败 submission=%s", outcome.submission_id)


async def drain_results() -> None:
    """节点流停止后，在数据库和 Redis 关闭前等待已接收的结果落库。"""
    if _RESULT_APPLY_TASKS:
        await asyncio.gather(*tuple(_RESULT_APPLY_TASKS), return_exceptions=True)


def _spawn_result_apply(outcome: jobs.JudgeOutcome) -> None:
    task = asyncio.create_task(_apply_result(outcome))
    _RESULT_APPLY_TASKS.add(task)
    task.add_done_callback(_RESULT_APPLY_TASKS.discard)


def _dispatch_result(result: judge_pb2.JudgeResult, conn: NodeConnection) -> None:
    """上行泵入口：校验与容量释放同步完成，落库转后台任务后立即返回。"""
    allowed = _consume_inflight(result, conn)
    if allowed is None:
        return
    try:
        outcome = _to_outcome(result, allowed_case_ids=allowed)
    except Exception:  # noqa: BLE001 - 非法结果丢弃，避免污染上行泵
        logger.exception("判题结果转换失败 submission=%s", result.submission_id)
        return
    _spawn_result_apply(outcome)


async def _handle_result(result: judge_pb2.JudgeResult, conn: NodeConnection) -> None:
    """同步落库入口（测试 / 内部直接调用）：保持调用方可见的串行语义。"""
    allowed = _consume_inflight(result, conn)
    if allowed is None:
        return
    outcome = _to_outcome(result, allowed_case_ids=allowed)
    storage = get_storage()
    async with SessionLocal() as db:
        applied = await jobs.apply_job_result(db, outcome, storage=storage)
        if not applied:
            logger.warning("忽略过期判题结果 submission=%s", result.submission_id)


def _to_run_outcome(result: judge_pb2.RunCodeResult) -> jobs.RunCodeOutcome:
    return jobs.RunCodeOutcome(
        request_id=result.request_id,
        status=result.status or SubmissionStatus.SYSTEM_ERROR,
        output=result.output or b"",
        error_message=result.error_message or None,
        time_used_ms=result.time_used_ms,
        memory_used_kb=result.memory_used_kb or None,
    )


async def _handle_run_code_result(result: judge_pb2.RunCodeResult, conn: NodeConnection) -> None:
    """只按本连接 pending_runs 关联唤醒；其他节点不能注入/伪造自测结果。"""
    try:
        fut = conn.pending_runs.get(result.request_id)
        if fut is not None and not fut.done():
            fut.set_result(_to_run_outcome(result))
    finally:
        notify_capacity_released()


class JudgeGatewayService(judge_pb2_grpc.JudgeGatewayServicer):
    """Connect 双向流：注册 → 下行作业泵 + 上行消息处理。"""

    async def Connect(  # noqa: N802 (gRPC 命名约定)
        self,
        request_iterator: asyncio.Iterator[judge_pb2.NodeMessage],
        context: grpc.aio.ServicerContext,
    ):
        settings = get_settings()
        first = await request_iterator.__anext__()
        if not first.HasField("register") or not _token_ok(first.register.token):
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, "invalid node token")

        node_id = (first.register.node_id or "").strip()
        if not node_id:
            # 不依赖 peer（含 IP:port / 方括号），生成不会污染 Redis key 的默认 ID
            node_id = f"node-{uuid.uuid4().hex[:12]}"
        if not _NODE_ID_RE.match(node_id):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "invalid node id")
        # 同 ID 且仍活跃：拒绝抢占，防止令牌泄露者顶掉在线节点并接管其 in-flight
        existing = REGISTRY.get(node_id)
        if existing is not None and not existing.is_stale():
            await context.abort(grpc.StatusCode.ALREADY_EXISTS, "node id already online")
        name = "".join(ch for ch in (first.register.name or "") if ch.isprintable())[: _NODE_NAME_MAX]
        conn = NodeConnection(
            node_id=node_id,
            name=name,
            capacity=first.register.capacity or 1,
            version=first.register.version or "",
            supports_spj=first.register.supports_spj,
            supports_sqlite=first.register.supports_sqlite,
            supports_php83=first.register.supports_php83,
        )
        REGISTRY.register(conn)
        await REGISTRY.redis_heartbeat(conn)
        logger.info("判题节点上线: %s (capacity=%s)", conn.node_id, conn.capacity)
        # 节点上线/重连：立即唤醒巡检消化积压（含断线期间滞留的 pending 提交）
        _MAINTENANCE_KICK.set()

        yield judge_pb2.ServerMessage(
            ack=judge_pb2.RegisterAck(
                node_id=conn.node_id,
                heartbeat_interval_seconds=settings.judge_heartbeat_interval_seconds,
            )
        )

        incoming = asyncio.create_task(_pump_incoming(request_iterator, context, conn))
        _attach_pump_watchdog(incoming, conn)
        try:
            while True:
                msg = await conn.outbox.get()
                if msg is None:
                    break
                yield msg
        finally:
            incoming.cancel()
            recovered = REGISTRY.unregister(conn)
            _fail_pending_runs(conn, reason="node offline")
            if recovered:
                # 仅本连接仍是注册连接时才回收（同 ID 重连后旧连接的迟到清理不再越权）
                await REGISTRY.remove_heartbeat(conn.node_id)
                await _reset_to_pending(recovered, reason="node offline")
            logger.info("判题节点离线: %s", conn.node_id)

    async def FetchProblemData(  # noqa: N802
        self,
        request: judge_pb2.ProblemDataRequest,
        context: grpc.aio.ServicerContext,
    ):
        metadata = dict(context.invocation_metadata())
        token = metadata.get(_NODE_TOKEN_METADATA_KEY, "")
        if not _token_ok(token):
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, "invalid node token")
        conn = REGISTRY.get(metadata.get(_NODE_ID_METADATA_KEY, ""))
        if conn is None:
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, "unknown node")
        try:
            problem_id = uuid.UUID(request.problem_id)
        except (ValueError, AttributeError, TypeError):
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "invalid problem id")
        if not _fetch_allowed(conn, str(problem_id), request.data_version or ""):
            await context.abort(
                grpc.StatusCode.PERMISSION_DENIED, "problem not assigned to this node"
            )
        async with SessionLocal() as db:
            plan = await jobs.build_problem_data_plan(
                db, problem_id, requested_version=request.data_version or None
            )
        if plan is None:
            return
        async with _FETCH_DATA_SEMAPHORE:
            async for path, content in jobs.stream_plan_files(plan, chunk_size=_FILE_CHUNK_BYTES):
                yield judge_pb2.FileChunk(path=path, content=content)


def _attach_pump_watchdog(incoming: asyncio.Task, conn: NodeConnection) -> None:
    """上行泵退出（流断开/异常）→ 向下行队列塞 None 哨兵，令 Connect 主循环退出
    并走 finally 清理（注销、自测置错、删心跳 key、重派 in-flight）。

    若没有这道联动，上行泵死亡后下行派发泵仍在空转：任务照常派给节点、
    结果却永远回不来，连接变成只有离线日志都没有的「僵尸连接」。
    """

    def _on_pump_done(task: asyncio.Task) -> None:
        if not task.cancelled():
            task.exception()  # 取出异常，避免 "Task exception was never retrieved" 告警
        try:
            conn.outbox.put_nowait(None)
        except Exception:  # noqa: BLE001 - 队列极端异常时放弃（连接随后由对端清理兜底）
            pass

    incoming.add_done_callback(_on_pump_done)


async def _pump_incoming(request_iterator, context: grpc.aio.ServicerContext, conn: NodeConnection) -> None:
    """上行消息泵：心跳桥接 Redis / 判题结果落库 / 自测结果唤醒等待方。

    单条消息处理失败（Redis、DB 瞬断等基础设施抖动）只记日志并跳过，不终止泵——
    否则一次抖动就杀掉上行流，心跳停写、结果丢失，而下行派发仍在继续。
    仅当流本身断开（EOF / 传输层错误）才退出，退出后由 watchdog 触发连接清理。
    """
    try:
        async for msg in request_iterator:
            conn.touch()
            kind = msg.WhichOneof("payload")
            try:
                if kind == "heartbeat":
                    conn.cpu_usage = max(_METRIC_PERCENT_MIN, min(_METRIC_PERCENT_MAX, msg.heartbeat.cpu_usage))
                    conn.memory_usage = max(_METRIC_PERCENT_MIN, min(_METRIC_PERCENT_MAX, msg.heartbeat.memory_usage))
                    await REGISTRY.redis_heartbeat(conn)
                elif kind == "result":
                    _dispatch_result(msg.result, conn)
                elif kind == "run_code_result":
                    await _handle_run_code_result(msg.run_code_result, conn)
            except Exception:  # noqa: BLE001 - 单条消息失败不终止流，保住连接活性
                logger.exception("节点 %s 上行消息处理失败（kind=%s），跳过该消息", conn.node_id, kind)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - 上行流断开（正常断线路径），记日志后退出
        logger.warning("节点 %s 上行流断开，触发连接清理", conn.node_id, exc_info=True)


def _job_message(bundle: jobs.JobBundle) -> judge_pb2.ServerMessage:
    """冻结作业描述 → gRPC 下行消息。"""
    return judge_pb2.ServerMessage(job=judge_pb2.SubmitJob(
        submission_id=bundle.submission_id,
        language=bundle.language,
        code=bundle.code,
        limits=_to_pb_limits(bundle.limits),
        problem_id=bundle.problem_id,
        data_version=bundle.data_version,
        stop_on_failure=bundle.stop_on_failure,
        spj=bundle.spj,
        sqlite_reference=bundle.sqlite_reference,
        cases=[
            judge_pb2.TestCaseFile(test_case_id=c.test_case_id, name=c.name, has_output=c.has_output,
                                   sqlite_standard_sha256=c.sqlite_standard_sha256)
            for c in bundle.cases
        ],
        dispatch_token=bundle.dispatch_token,
    ))


async def send_job(node_id: str, job: jobs.JobBundle | uuid.UUID) -> bool:
    """把作业推入指定节点的下行队列；返回是否成功。

    常规入口传已认领的 JobBundle（派发链路一次会话装配）；UUID 为旧调用兼容，
    自行 build_job_bundle。enqueue 与 inflight 簿记保持不变。
    """
    conn = REGISTRY.get(node_id)
    if conn is None:
        return False
    # 认领与入队之间可能被其他派发抢占容量：复核后再投递，避免堆进节点 semaphore 队列
    if conn.task_count >= conn.capacity:
        return False
    sid_str = job.submission_id if isinstance(job, jobs.JobBundle) else str(job)
    # 残留簿记清理：重复派发的正确性由 build_job_bundle 的原子认领保证
    conn.inflight.discard(sid_str)
    conn.inflight_meta.pop(sid_str, None)
    conn.inflight_tokens.pop(sid_str, None)
    if isinstance(job, jobs.JobBundle):
        bundle = job
    else:
        async with SessionLocal() as db:
            bundle = await jobs.build_job_bundle(db, job)
            if bundle is None:
                return False
    if not conn.supports_language(bundle.language) or (bundle.spj and not conn.supports_spj):
        return False
    # 先登记再投递：节点收到作业后可能立即 FetchProblemData，白名单必须已可见
    conn.inflight.add(sid_str)
    conn.inflight_meta[sid_str] = (bundle.problem_id, bundle.data_version)
    conn.inflight_cases[sid_str] = frozenset(c.test_case_id for c in bundle.cases)
    conn.inflight_tokens[sid_str] = bundle.dispatch_token
    conn.outbox.put_nowait(_job_message(bundle))
    return True


async def _reset_to_pending(
    submission_ids: set[str], *, reason: str, release_dispatch_lock: bool = True
) -> None:
    """重置为 pending 并（默认）释放本轮派发锁、踢醒巡检。

    release_dispatch_lock=False 供维护循环内部使用：该路径已持有短锁，
    重置后紧接派发，避免刚释放的锁被其他轮次重复处理。
    """
    if not submission_ids:
        return
    # 先摘除所有连接上的在途簿记：半开重连的 register 移交不得继承已重置的作业，
    # 否则旧执行者的迟到结果会被当成当前派发接受（派发令牌是第二道防线）
    REGISTRY.drop_inflight(submission_ids)
    r = get_redis()
    # 尝试计数 incr/expire 批量化，避免逐条往返
    async with r.pipeline(transaction=False) as pipe:
        for raw in submission_ids:
            key = f"{JUDGE_ATTEMPTS_KEY_PREFIX}{raw}"
            pipe.incr(key)
            pipe.expire(key, _ATTEMPT_TTL_SECONDS)
        results = await pipe.execute()
    retry_ok: list[uuid.UUID] = []
    for raw, (n, _) in zip(submission_ids, zip(results[0::2], results[1::2])):
        sid = uuid.UUID(raw)
        if n >= _MAX_REQUEUE_ATTEMPTS:
            await jobs.fail_retry_exhausted(sid)
            logger.warning("提交 %s 重派超过 %s 次，转 system_error（%s）", raw, _MAX_REQUEUE_ATTEMPTS, reason)
        else:
            retry_ok.append(sid)
    if not retry_ok:
        return
    async with SessionLocal() as db:
        await db.execute(
            update(Submission)
            .where(Submission.id.in_(retry_ok), Submission.status == SubmissionStatus.JUDGING)
            .values(status=SubmissionStatus.PENDING, updated_at=datetime.now(timezone.utc))
        )
        await db.commit()
    if release_dispatch_lock:
        # 断线 / 判死路径不持有本轮短锁：残留的 300s 在途锁会把重派挡回队列，
        # 必须主动释放并踢醒巡检，回收的提交才能立即被消化
        async with r.pipeline(transaction=False) as pipe:
            for sid in retry_ok:
                pipe.delete(f"{JUDGE_REQUEUE_KEY_PREFIX}{sid}")
            await pipe.execute()
        notify_capacity_released()
    logger.info("回收 %s 个 in-flight 提交（%s）", len(submission_ids), reason)


def _find_conn_by_submission(submission_id: str) -> NodeConnection | None:
    """仅用于取消信号定位在途节点；结果落库必须按消息来源连接校验。"""
    for conn in REGISTRY.list_nodes():
        if submission_id in conn.inflight:
            return conn
    return None


def _send_cancel(submission_id: str) -> None:
    conn = _find_conn_by_submission(submission_id)
    if conn is None:
        return
    conn.outbox.put_nowait(judge_pb2.ServerMessage(
        cancel=judge_pb2.CancelJob(submission_id=submission_id)
    ))


async def _concurrency_limit(db: AsyncSession) -> int:
    from app.services.system_config import ConfigService
    from app.services.sandbox_config import load_sandbox_concurrency

    return await load_sandbox_concurrency(ConfigService(db))


async def maintenance_once(scan_interval: int, now: datetime | None = None) -> None:
    """单轮巡检（maintenance_loop 循环体，独立成函数便于测试注入）。

    - 候选只取提交 id，不把 submissions.code 等大字段载入巡检会话；
    - judging 超过 _JUDGING_STALE_SECONDS 先取消 / 复位回收（占用容量预算）；
    - pending 不设滞留门槛，单轮至多处理在线节点空闲槽位数（+ 少量缓冲），
      free_slots <= 0 时直接返回、不抢 Redis 锁（容量释放事件会再次踢醒）。
    """
    now = now or datetime.now(timezone.utc)
    judging_deadline = now - timedelta(seconds=_JUDGING_STALE_SECONDS)
    r = get_redis()
    # 空闲槽位按活节点计算；离线节点不贡献容量。stale 复位后重派同样占一个槽位。
    free_slots = sum(max(0, conn.capacity - conn.task_count) for conn in _live_nodes())
    async with SessionLocal() as db:
        if free_slots:
            remaining = await _concurrency_limit(db) - await active_judge_count()
            free_slots = min(free_slots, max(0, remaining))
        stale_ids = list(
            (
                await db.execute(
                    select(Submission.id).where(
                        Submission.status == SubmissionStatus.JUDGING,
                        Submission.updated_at < judging_deadline,
                    ).order_by(Submission.updated_at, Submission.id).limit(_MAINTENANCE_SCAN_LIMIT)
                )
            ).scalars().all()
        )

    async def _recover(submission_id: uuid.UUID) -> bool:
        lock_key = f"{JUDGE_REQUEUE_KEY_PREFIX}{submission_id}"
        # 先以极短 TTL 上锁防同轮 / 并发轮次重复处理；派发成功后再升级为在途保护窗。
        # 失败（无在线节点、满载、认领竞态）不冻结积压：1s 后由调用方统一安排踢醒重试。
        if not await r.set(lock_key, "1", nx=True, ex=_REQUEUE_RETRY_TTL_SECONDS):
            return False
        if await dispatch_submission(submission_id):
            logger.info("巡检重派提交 %s", submission_id)
            await r.set(lock_key, "1", ex=_REQUEUE_LOCK_TTL_SECONDS)
            return True
        return False

    # 判死回收优先：每个复位条目重派时也占用一个空闲槽位。
    for sid in stale_ids:
        lock_key = f"{JUDGE_REQUEUE_KEY_PREFIX}{sid}"
        if not await r.set(lock_key, "1", nx=True, ex=_REQUEUE_RETRY_TTL_SECONDS):
            continue
        _send_cancel(str(sid))
        # 已持有本轮短锁：重置时不释放，随后派发成功再升级为在途保护
        await _reset_to_pending({str(sid)}, reason="judging stale", release_dispatch_lock=False)
        free_slots = max(0, free_slots - 1)
        if await dispatch_submission(sid):
            logger.info("巡检重派提交 %s", sid)
            await r.set(lock_key, "1", ex=_REQUEUE_LOCK_TTL_SECONDS)

    if free_slots <= 0:
        return
    # 有空位才查 pending：满载时这一轮省掉一次 200 行的索引扫描。
    async with SessionLocal() as db:
        pending_ids = list(
            (
                await db.execute(
                    select(Submission.id).where(
                        Submission.status == SubmissionStatus.PENDING,
                    ).order_by(Submission.updated_at, Submission.id).limit(_MAINTENANCE_SCAN_LIMIT)
                )
            ).scalars().all()
        )
    # 候选循环：遍历 pending 直到填满空闲槽位，锁冲突 / 派发失败的条目跳过继续，
    # 避免队首被锁住的条目把整轮预算吃光（旧实现固定只试前 free_slots+4 条）。
    dispatched = 0
    need_retry = False
    for sid in pending_ids:
        if dispatched >= free_slots:
            break
        if await _recover(sid):
            dispatched += 1
        else:
            need_retry = True
    if need_retry:
        _schedule_kick(1.0)


async def maintenance_loop(interval: int | None = None) -> None:
    """周期兜底巡检：pending 有空位即派；judging 超时未完成 → 重置并重派。

    节点容量释放、注册（含断线重连）均会 set 踢醒事件，积压立即消化、不等扫描周期。
    """
    scan_interval = _PENDING_RESCAN_SECONDS if interval is None else max(0, interval)
    while True:
        try:
            try:
                await asyncio.wait_for(_MAINTENANCE_KICK.wait(), timeout=scan_interval)
            except asyncio.TimeoutError:
                pass
            _MAINTENANCE_KICK.clear()
            await maintenance_once(scan_interval)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 巡检失败不影响主流程
            logger.exception("判题巡检循环异常")


async def _release_dispatch_claim(submission_id: uuid.UUID) -> None:
    """认领后投递失败（容量被抢占 / 节点断线）：立即回滚 pending，避免卡 5min。

    不增加重派次数：本次并未真正下发执行，属于派发竞态而非执行失败。
    """
    async with SessionLocal() as db:
        await db.execute(
            update(Submission)
            .where(
                Submission.id == submission_id,
                Submission.status == SubmissionStatus.JUDGING,
            )
            .values(
                status=SubmissionStatus.PENDING,
                dispatch_token=None,
                updated_at=datetime.now(timezone.utc),
            )
        )
        await db.commit()
    notify_capacity_released()
    # 认领回滚说明本轮派发未落地：1s 后重试，避免等 30s 巡检周期
    _schedule_kick(1.0)


async def dispatch_submission(submission_id: uuid.UUID) -> str | None:
    """单会话派发：加载上下文 → SPJ 能力过滤 → 最小负载节点 → 原子认领 → 投递。

    无在线 / 可用节点时不认领，提交保持 pending 留待巡检（容量释放事件会踢醒）。
    SPJ 题只派给 supports_spj 节点（旧节点会忽略 spj 标记、退化为默认比对静默误判）；
    完全无支持节点时由 fail_no_spj_node 原子认领后落 system_error（docs/contracts.md §10.6）。
    """
    # 先看本地有没有可用节点：无节点时提交保持 pending，没必要装配上下文
    # （提交 / 题目 / 沙箱配置 / 全部测试点元数据 + 指纹，共 4~5 条查询）。
    nodes = _available_nodes()
    if not nodes:
        return None
    async with SessionLocal() as db:
        from app.core.exceptions import APIError
        from app.services.sandbox_config import load_sandbox_snapshot
        from app.services.system_config import ConfigService

        try:
            sandbox = await load_sandbox_snapshot(ConfigService(db))
        except APIError:
            await jobs.fail_unsupported(submission_id, "invalid judge configuration")
            return None
        limit = max(1, sandbox.max_concurrent)
        if not has_judge_capacity(limit):
            return None
        context = await jobs.load_dispatch_context(db, submission_id, sandbox=sandbox)
        if context is None:
            return None
        language = context.submission.language
        nodes = [n for n in nodes if n.supports_language(language)]
        if not nodes:
            if not any(n.supports_language(language) for n in _live_nodes()):
                label = {"sqlite": "SQLite", "php8.3": "PHP 8.3"}.get(language, language)
                await jobs.fail_unsupported(submission_id, f"no judge node supports {label}")
            return None
        if context.spj:
            nodes = _available_nodes([n for n in nodes if n.supports_spj])
            if not nodes:
                if not any(n.supports_language(language) and n.supports_spj for n in _live_nodes()):
                    await jobs.fail_no_spj_node(submission_id)
                return None
        bundle = await jobs.build_job_bundle(db, submission_id, context=context)
        if bundle is None:
            return None
        ordered = sorted(nodes, key=lambda n: (n.task_count, n.node_id))
    # 按负载顺序逐个尝试：认领与入队之间容量可能被其他派发抢占，
    # 多节点部署时换下一个节点；全部失败才回滚 pending。
    for node in ordered:
        if not has_judge_capacity(limit):
            break
        if await send_job(node.node_id, bundle):
            return node.node_id
    await _release_dispatch_claim(submission_id)
    return None


async def commit_and_dispatch(db: AsyncSession, submission: Submission) -> None:
    """交题端点共用收尾：显式提交事务后派发判题作业。

    submission 必须先持久化（commit），dispatch 才能在独立会话中查到它；
    所有交题入口（题目 / 比赛 / 题单 / 团队）统一走此函数，避免复制遗漏。
    """
    await db.commit()
    if get_settings().backend_role == "all":
        await dispatch_submission(submission.id)
        return
    try:
        await asyncio.wait_for(get_redis().publish(NOTIFY_CHANNEL, str(submission.id)), 1)
    except Exception:
        logger.warning("提交 %s 已落库，通知失败，等待网关巡检", submission.id, exc_info=True)


NOTIFY_CHANNEL = "judge:notify"


async def listen_for_submissions() -> None:
    """通知仅用于唤醒，启动和重连后主动补扫，PostgreSQL 是唯一队列。"""
    while True:
        try:
            async with get_redis().pubsub() as subscription:
                await subscription.subscribe(NOTIFY_CHANNEL)
                async for message in subscription.listen():
                    if message["type"] in ("subscribe", "message"):
                        notify_capacity_released()
        except Exception:
            logger.exception("判题通知订阅中断，稍后重连")
        await asyncio.sleep(2)


def _fail_pending_runs(conn: NodeConnection, *, reason: str) -> None:
    """节点断线 / 重连：该连接名下未完成的自测请求全部置错，等待方立即失败。"""
    for fut in conn.pending_runs.values():
        if not fut.done():
            fut.set_exception(GatewayUnavailableError(f"node offline: {reason}"))
    conn.pending_runs.clear()


async def dispatch_run_code(
    *,
    problem,
    sandbox_config,
    language: str,
    code: bytes,
    stdin_data: bytes,
    max_concurrent: int,
) -> jobs.RunCodeOutcome:
    """用户自测派发（docs/contracts.md §10.8）：

    - 负载最低节点优先；作业不落库，等待节点沿流回传 RunCodeResult。
    - 无在线节点 / 并发上限已满 → 立即失败；整链路超时兜底 _RUN_TIMEOUT_SECONDS。
    - 节点断线时 pending Future 被置错，等待方即时感知。

    运行限制按语言比例换算（基准取题目 time_limit_ms / memory_limit_mb），
    编译预算由节点侧按运行限制独立推导（与正式判题一致）。
    """
    if not _live_nodes():
        raise GatewayUnavailableError("no judge node online")
    limits, _ = jobs.resolve_limits(problem, sandbox_config)
    return await run_with_limits(language, code, stdin_data, max_concurrent, limits)


async def run_with_limits(language: str, code: bytes, stdin_data: bytes,
                          max_concurrent: int, limits: jobs.ResourceLimits) -> jobs.RunCodeOutcome:
    live = [node for node in _live_nodes() if node.supports_language(language)]
    if not live:
        raise GatewayUnavailableError("no judge node online")
    if await active_judge_count() >= max(1, max_concurrent):
        raise GatewayBusyError("judge concurrency limit reached")
    nodes = _available_nodes(live)
    if not nodes:
        raise GatewayBusyError("judge concurrency limit reached")

    request_id = uuid.uuid4().hex
    best = min(nodes, key=lambda n: (n.task_count, n.node_id))
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    best.pending_runs[request_id] = fut
    try:
        best.outbox.put_nowait(judge_pb2.ServerMessage(run_code=judge_pb2.RunCodeJob(
            request_id=request_id,
            language=language,
            code=code,
            input=stdin_data,
            limits=_to_pb_limits(limits),
        )))
        try:
            return await asyncio.wait_for(fut, timeout=_RUN_TIMEOUT_SECONDS)
        except asyncio.TimeoutError as exc:
            raise GatewayTimeoutError("selftest result timeout") from exc
    finally:
        best.pending_runs.pop(request_id, None)
        notify_capacity_released()


async def start_grpc_server() -> grpc.aio.Server | None:
    settings = get_settings()
    if not settings.gateway_tokens:
        logger.warning("未配置 JUDGE_GATEWAY_TOKENS，判题网关不启动")
        return None
    server = grpc.aio.server(options=(*_GRPC_SERVER_OPTIONS, ("grpc.so_reuseport", 0)))
    judge_pb2_grpc.add_JudgeGatewayServicer_to_server(JudgeGatewayService(), server)
    bind = f"{settings.judge_grpc_host}:{settings.judge_grpc_port}"
    _warn_plaintext_bind(settings.judge_grpc_host)
    server.add_insecure_port(bind)
    await server.start()
    logger.info("判题网关已启动 %s", bind)
    return server


__all__ = [
    "REGISTRY",
    "JudgeGatewayService",
    "dispatch_submission",
    "dispatch_run_code",
    "maintenance_loop",
    "start_grpc_server",
]
