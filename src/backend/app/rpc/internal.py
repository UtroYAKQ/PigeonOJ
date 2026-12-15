"""仅在受信内网独立端口提供 unary gRPC，Pydantic JSON 编解码，绝不传输 ORM 对象。"""
from __future__ import annotations

import hmac
import logging

import grpc
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.rpc import judge_gateway as gateway
from app.rpc import judge_jobs as jobs
from app.schemas.admin import SandboxNodeOut
from app.settings.config import get_settings

logger = logging.getLogger(__name__)
_SERVICE = "pigeonoj.internal.v1.Gateway"
_channel: grpc.aio.Channel | None = None


class _Run(BaseModel):
    model_config = ConfigDict(ser_json_bytes="base64", val_json_bytes="base64")
    language: str
    code: bytes = Field(max_length=65536)
    stdin_data: bytes = Field(max_length=65536)
    max_concurrent: int
    limits: jobs.ResourceLimits


class _Result(BaseModel):
    model_config = ConfigDict(ser_json_bytes="base64", val_json_bytes="base64")
    outcome: jobs.RunCodeOutcome


class _Nodes(BaseModel):
    nodes: list[SandboxNodeOut]


def _nodes() -> _Nodes:
    return _Nodes(nodes=[node.to_payload() for node in gateway.REGISTRY.list_nodes()
                         if not node.is_stale()])


async def _authorize(context: grpc.aio.ServicerContext) -> None:
    token = dict(context.invocation_metadata()).get("x-judge-token", "")
    expected = get_settings().judge_internal_token
    if not expected or not hmac.compare_digest(token, expected):
        await context.abort(grpc.StatusCode.UNAUTHENTICATED, "invalid internal token")


async def _list_nodes(request, context):
    await _authorize(context)
    return _nodes().model_dump_json().encode()


async def _run(request, context):
    await _authorize(context)
    try:
        job = _Run.model_validate_json(request)
        result = await gateway.run_with_limits(
            job.language, job.code, job.stdin_data, job.max_concurrent, job.limits
        )
        return _Result(outcome=result).model_dump_json().encode()
    except ValidationError:
        await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "invalid job")
    except gateway.GatewayUnavailableError:
        await context.abort(grpc.StatusCode.UNAVAILABLE, "node offline")
    except gateway.GatewayBusyError:
        await context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, "busy")
    except gateway.GatewayTimeoutError:
        await context.abort(grpc.StatusCode.DEADLINE_EXCEEDED, "timeout")


async def start_server() -> grpc.aio.Server:
    server = grpc.aio.server(options=(*gateway._GRPC_SERVER_OPTIONS, ("grpc.so_reuseport", 0)))
    server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(_SERVICE, {
        "ListNodes": grpc.unary_unary_rpc_method_handler(_list_nodes),
        "RunCode": grpc.unary_unary_rpc_method_handler(_run),
    }),))
    server.add_insecure_port(get_settings().judge_internal_bind)
    await server.start()
    return server


async def close_channel() -> None:
    global _channel
    if _channel is not None:
        await _channel.close()
        _channel = None


async def _call(method: str, data: bytes, timeout: float) -> bytes:
    global _channel
    settings = get_settings()
    if _channel is None:
        _channel = grpc.aio.insecure_channel(
            settings.judge_internal_target, options=gateway._GRPC_SERVER_OPTIONS
        )
    try:
        return await _channel.unary_unary(f"/{_SERVICE}/{method}")(
            data, timeout=timeout, metadata=(("x-judge-token", settings.judge_internal_token),)
        )
    except grpc.aio.AioRpcError as exc:
        if exc.code() == grpc.StatusCode.RESOURCE_EXHAUSTED:
            raise gateway.GatewayBusyError from exc
        if exc.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
            raise gateway.GatewayTimeoutError from exc
        raise gateway.GatewayUnavailableError(exc.code().name) from exc


async def list_nodes(*, strict: bool = False) -> list[SandboxNodeOut]:
    if get_settings().backend_role == "all":
        return _nodes().nodes
    try:
        return _Nodes.model_validate_json(await _call("ListNodes", b"", 2)).nodes
    except (gateway.GatewayUnavailableError, gateway.GatewayTimeoutError, gateway.GatewayBusyError):
        if strict:
            raise
        logger.warning("判题网关不可达，按无在线节点处理", exc_info=True)
        return []


async def has_judge_capacity(max_concurrent: int) -> bool:
    if get_settings().backend_role == "all":
        return gateway.has_judge_capacity(max_concurrent)
    nodes = await list_nodes()
    return sum(node.running_tasks for node in nodes) < max(1, max_concurrent)


async def dispatch_run_code(*, problem, sandbox_config, language, code, stdin_data, max_concurrent):
    if get_settings().backend_role == "all":
        return await gateway.dispatch_run_code(
            problem=problem, sandbox_config=sandbox_config, language=language, code=code,
            stdin_data=stdin_data, max_concurrent=max_concurrent,
        )
    limits, _ = jobs.resolve_limits(problem, sandbox_config)
    payload = _Run(language=language, code=code, stdin_data=stdin_data,
                   max_concurrent=max_concurrent, limits=limits)
    raw = await _call("RunCode", payload.model_dump_json().encode(), gateway._RUN_TIMEOUT_SECONDS + 2)
    return _Result.model_validate_json(raw).outcome
