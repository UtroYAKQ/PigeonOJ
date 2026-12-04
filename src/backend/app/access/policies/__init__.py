"""各资源上下文与作用域的策略实现。"""
from app.access.policies.content import (
    CodeSharePolicy,
    CommentPolicy,
    ContentPolicy,
    SolutionPolicy,
)
from app.access.policies.contest import ContestPolicy, ContestScopePolicy
from app.access.policies.problem import ProblemPolicy
from app.access.policies.problem_set import ProblemSetPolicy
from app.access.policies.team import TeamPolicy

__all__ = [
    "CodeSharePolicy",
    "CommentPolicy",
    "ContentPolicy",
    "ContestPolicy",
    "ContestScopePolicy",
    "ProblemPolicy",
    "ProblemSetPolicy",
    "SolutionPolicy",
    "TeamPolicy",
]