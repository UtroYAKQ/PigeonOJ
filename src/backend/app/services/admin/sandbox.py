"""沙箱节点运维视图：进程内注册表与 Redis 心跳。"""
from __future__ import annotations
import json
import logging
from app.schemas.admin import (
    SandboxNodeOut,
)
from app.core.redis import SANDBOX_NODE_KEY_PREFIX, get_redis

logger = logging.getLogger(__name__)

class SandboxService:
    """沙箱节点状态：在线节点来自 gRPC 网关注册表，Redis 心跳视图用于运维面板。"""

    async def list_nodes(self) -> list[SandboxNodeOut]:
        """在线节点（与 /sandbox/health 原有语义一致：进程内注册表实时连接）。"""
        # 延迟导入：rpc 网关模块持有引擎与注册表单例，且其依赖链会回引 services，
        # 顶部导入会形成真实循环（docs/architecture.md 服务层导入约定）。
        from app.rpc.judge_gateway import REGISTRY

        return [conn.to_payload() for conn in REGISTRY.list_nodes()]

    async def status(self) -> list[SandboxNodeOut]:
        r = get_redis()
        keys = [key async for key in r.scan_iter(f"{SANDBOX_NODE_KEY_PREFIX}*", count=100)]
        if not keys:
            return []
        raws = await r.mget(*keys)
        nodes: list[SandboxNodeOut] = []
        for raw in raws:
            if not raw:
                continue
            try:
                data = json.loads(raw)
                nodes.append(SandboxNodeOut(**data))
            except Exception:
                logger.warning("sandbox node key 解析失败", exc_info=True)
        return nodes
