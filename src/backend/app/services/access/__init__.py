"""统一权限判定层：资源策略 × 作用域角色。

业务服务只调用 policy/require，不再各自拼可见性条件；新增业务权限时扩展
Action、Policy 或角色端口即可，调用点保持稳定。
"""
from app.services.access.actions import Action
from app.services.access.decision import AccessDecision, require
from app.services.access.policy import AccessPolicy, PolicyRegistry
from app.services.access.scope import Scope, ScopeKind

__all__ = [
    "AccessDecision",
    "AccessPolicy",
    "Action",
    "PolicyRegistry",
    "Scope",
    "ScopeKind",
    "require",
]