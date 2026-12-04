"""各资源上下文与作用域的策略实现。"""
from app.access.policies.contest import ContestPolicy, ContestScopePolicy
from app.access.policies.problem import ProblemPolicy
from app.access.policies.problem_set import ProblemSetPolicy

__all__ = ["ContestPolicy", "ContestScopePolicy", "ProblemPolicy", "ProblemSetPolicy"]