"""统一权限判定层：Subject / Scope / Environment / Action → Decision。

业务服务只调用 ResourcePolicy / ScopePolicy，不再各自拼可见性条件；
新增业务权限时扩展 Action、Capability、Policy 或 Actor 能力即可。
"""
from app.access.context import (
    GATE_ORG,
    GATE_VISIBILITY,
    Action,
    Actor,
    Capability,
    ContestState,
    Environment,
    Scope,
    ScopeKind,
    org_role_allows,
    team_role_allows,
)
from app.access.decision import AccessDecision
from app.access.policies import (
    ContestPolicy,
    ContestScopePolicy,
    ProblemPolicy,
    ProblemSetPolicy,
)
from app.access.policy import ResourcePolicy, ScopePolicy, require

__all__ = [
    "AccessDecision",
    "Action",
    "Actor",
    "Capability",
    "ContestPolicy",
    "ContestScopePolicy",
    "ContestState",
    "Environment",
    "GATE_ORG",
    "GATE_VISIBILITY",
    "ProblemPolicy",
    "ProblemSetPolicy",
    "ResourcePolicy",
    "Scope",
    "ScopeKind",
    "ScopePolicy",
    "org_role_allows",
    "require",
    "team_role_allows",
]