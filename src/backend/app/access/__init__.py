"""统一权限判定层：Subject × Resource × Action × Scope × Environment → Decision。

业务服务只经 PolicySet / require / 作用域角色门执行；未声明的动作默认拒绝。
新增业务权限时扩展 Action、Capability、Policy 或 Actor 能力即可。
"""
from app.access.context import (
    GATE_ORG,
    GATE_VISIBILITY,
    AccessField,
    AccessRequest,
    Action,
    Actor,
    Capability,
    ContestState,
    Environment,
    Scope,
    ScopeKind,
    SubmissionScope,
    org_level,
    org_role_allows,
    team_level,
    team_role_allows,
)
from app.access.grant import ProblemGrant
from app.access.decision import AccessDecision
from app.access.filters import PracticeCandidate, PracticeEligibilityFilter, ProblemVisibilityFilter
from app.access.policies import (
    PlazaPostPolicy,
    CommentPolicy,
    ContentPolicy,
    ContestPolicy,
    ContestScopePolicy,
    ProblemPolicy,
    ProblemSetPolicy,
    SolutionPolicy,
    TeamPolicy,
)
from app.access.policies.contest import contest_phase
from app.access.policies.submission import HomeworkPolicy, SubmissionPolicy, VirtualContestPolicy
from app.access.policy import (
    PolicySet,
    ResourcePolicy,
    ScopePolicy,
    require,
    require_org_role,
    require_site_admin,
    require_team_role,
)

__all__ = [
    "HomeworkPolicy",
    "SubmissionPolicy",
    "VirtualContestPolicy",
    "ProblemGrant",
    "AccessDecision",
    "AccessField",
    "AccessRequest",
    "Action",
    "Actor",
    "Capability",
    "PlazaPostPolicy",
    "CommentPolicy",
    "ContentPolicy",
    "ContestPolicy",
    "ContestScopePolicy",
    "ContestState",
    "Environment",
    "GATE_ORG",
    "GATE_VISIBILITY",
    "PolicySet",
    "ProblemPolicy",
    "ProblemSetPolicy",
    "ProblemVisibilityFilter",
    "PracticeCandidate",
    "PracticeEligibilityFilter",
    "ResourcePolicy",
    "Scope",
    "ScopeKind",
    "SubmissionScope",
    "ScopePolicy",
    "SolutionPolicy",
    "TeamPolicy",
    "contest_phase",
    "org_level",
    "org_role_allows",
    "require",
    "require_org_role",
    "require_site_admin",
    "require_team_role",
    "team_level",
    "team_role_allows",
]