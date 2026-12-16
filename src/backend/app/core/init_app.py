"""应用初始化：生命周期、中间件、异常处理器与路由注册（create_app 组装件）。"""
from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI

from app.core.database import SessionLocal
from app.core.exceptions import register_exception_handlers
from app.core.middlewares import audit_log_writer
from app.core.redis import close_redis


@asynccontextmanager
async def lifespan(_: FastAPI):
    from app.settings.config import get_settings

    role = get_settings().backend_role
    if role not in ("api", "all"):
        raise RuntimeError("HTTP 进程只支持 all 或 api")
    async with runtime(role):
        yield


@asynccontextmanager
async def runtime(role: str):
    """本地 all 共用一套生命周期，生产各角色只启动自己的协程。"""
    from app.core.database import engine
    from app.core.metrics import publish_loop
    from app.rpc import internal, judge_gateway
    from app.services.storage_maintenance import storage_maintenance_loop

    async with AsyncExitStack() as stack:
        stack.push_async_callback(engine.dispose)
        stack.push_async_callback(close_redis)
        stack.push_async_callback(internal.close_channel)
        if role in ("api", "all"):
            await audit_log_writer.start()
            stack.push_async_callback(audit_log_writer.close)
        if role in ("gateway", "all"):
            stack.push_async_callback(judge_gateway.drain_results)
            server = await judge_gateway.start_grpc_server()
            if server is not None:
                stack.push_async_callback(server.stop, 5)
        if role == "gateway":
            server = await internal.start_server()
            stack.push_async_callback(server.stop, 5)

        async with asyncio.TaskGroup() as group:
            tasks = []
            if role in ("gateway", "all"):
                tasks.append(group.create_task(judge_gateway.maintenance_loop()))
            if role == "gateway":
                tasks.append(group.create_task(judge_gateway.listen_for_submissions()))
            if role in ("scheduler", "all"):
                tasks.extend(group.create_task(loop()) for loop in (
                    contest_transition_loop, system_status_loop, storage_maintenance_loop,
                ))
            if role == "api":
                tasks.append(group.create_task(publish_loop()))
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()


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
    """服务器状态采样循环：首轮立即执行，之后按 interval 刷新快照。"""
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
    from app.api.v1 import inbox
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
    app.include_router(inbox.router, prefix=prefix)
    app.include_router(community_routes.router, prefix=prefix)
    app.include_router(admin_routes.router, prefix=prefix)
