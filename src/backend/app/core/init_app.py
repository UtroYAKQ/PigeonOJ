"""应用初始化：生命周期、中间件、异常处理器与路由注册（create_app 组装件）。"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.database import SessionLocal
from app.core.exceptions import register_exception_handlers
from app.core.middlewares import audit_log_writer
from app.core.redis import close_redis


@asynccontextmanager
async def lifespan(_: FastAPI):
    """应用生命周期：启动判题网关 gRPC 服务、巡检循环与比赛状态推进，退出时优雅关闭。"""
    from app.rpc import judge_gateway
    from app.services.storage_maintenance import storage_maintenance_loop

    grpc_server = await judge_gateway.start_grpc_server()
    await audit_log_writer.start()
    maint_task = asyncio.create_task(judge_gateway.maintenance_loop())
    contest_task = asyncio.create_task(contest_transition_loop())
    status_task = asyncio.create_task(system_status_loop())
    storage_task = asyncio.create_task(storage_maintenance_loop())
    try:
        yield
    finally:
        maint_task.cancel()
        try:
            await maint_task
        except asyncio.CancelledError:
            pass
        contest_task.cancel()
        try:
            await contest_task
        except asyncio.CancelledError:
            pass
        status_task.cancel()
        try:
            await status_task
        except asyncio.CancelledError:
            pass
        storage_task.cancel()
        try:
            await storage_task
        except asyncio.CancelledError:
            pass
        if grpc_server is not None:
            await grpc_server.stop(grace=5)
        # 停 gRPC 后、关 Redis 前 drain 日志队列（写库仍可用）
        await audit_log_writer.close()
        await close_redis()


async def contest_transition_loop(interval: int = 30) -> None:
    """比赛状态推进循环：开赛 / 自动封榜 / 结束（解冻始终人工触发）。"""
    from app.services.contest import ContestService

    while True:
        try:
            await asyncio.sleep(interval)
            async with SessionLocal() as db:
                await ContestService(db).transition()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 单轮失败不影响后续推进
            import logging

            logging.getLogger(__name__).exception("比赛状态推进循环异常")


async def system_status_loop(interval: int = 15) -> None:
    """服务器状态采样循环：首轮立即执行，之后按 interval 刷新进程内快照。"""
    from app.services.admin import SandboxService, SystemStatusService

    service = SystemStatusService(SandboxService())
    first_round = True
    while True:
        try:
            async with SessionLocal() as db:
                await service.collect(db)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 单轮采样失败不影响服务
            import logging

            logging.getLogger(__name__).exception("服务器状态采样循环异常")
        # CPU 使用率需两次累计值差分：首轮后 2s 补采一次，页面不必等 15s
        await asyncio.sleep(2 if first_round else interval)
        first_round = False


def register_exceptions(app: FastAPI) -> None:
    """统一异常处理：业务异常 APIError 与 HTTPException 均转成 {code, message, data} 信封。"""
    register_exception_handlers(app)


def register_routers(app: FastAPI, prefix: str = "/api/v1") -> None:
    """注册业务路由（统一前缀 /api/v1）与系统基础端点。"""
    from app.api.v1 import base
    from app.api.v1 import admin as admin_routes
    from app.api.v1 import community as community_routes
    from app.api.v1 import contests as contest_routes
    from app.api.v1 import files as files_routes
    from app.api.v1 import judge as judge_routes
    from app.api.v1 import orgs as org_routes
    from app.api.v1 import problem_sets as problem_sets_routes
    from app.api.v1 import problems as problems_routes
    from app.api.v1 import teams as team_routes
    from app.api.v1 import users as users_routes

    # 系统端点：/health 根级、/api/v1/site-config
    app.include_router(base.router)
    app.include_router(base.v1_router)
    # 业务模块路由（统一前缀）
    app.include_router(users_routes.router, prefix=prefix)
    app.include_router(files_routes.router, prefix=prefix)
    app.include_router(problems_routes.router, prefix=prefix)
    app.include_router(problem_sets_routes.router, prefix=prefix)
    app.include_router(contest_routes.router, prefix=prefix)
    app.include_router(judge_routes.router, prefix=prefix)
    app.include_router(team_routes.router, prefix=prefix)
    app.include_router(org_routes.router, prefix=prefix)
    app.include_router(community_routes.router, prefix=prefix)
    app.include_router(admin_routes.router, prefix=prefix)
