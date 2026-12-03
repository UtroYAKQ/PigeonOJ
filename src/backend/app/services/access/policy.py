"""资源策略 / 作用域策略契约与统一执行入口（PEP）。

- ResourcePolicy：资源自身规则，产出基础 Decision。
- ScopePolicy：作用域附加规则，只允许在基础 Decision 上收紧。
- require：把拒绝映射为既有错误码，调用方不再自拼 code/HTTP 状态。
"""
from __future__ import annotations

from typing import Protocol

from app.core.exceptions import APIError, AUTH_FORBIDDEN
from app.services.access.context import Action, Actor, Environment, Scope
from app.services.access.decision import AccessDecision


class ResourcePolicy(Protocol):
    async def authorize(
        self,
        actor: Actor | None,
        resource: object,
        scope: Scope,
        environment: Environment,
        action: Action,
    ) -> AccessDecision: ...


class ScopePolicy(Protocol):
    async def apply(
        self,
        decision: AccessDecision,
        actor: Actor | None,
        resource: object,
        scope: Scope,
        environment: Environment,
        action: Action,
    ) -> AccessDecision: ...


async def require(
    policy: ResourcePolicy,
    actor: Actor | None,
    resource: object,
    scope: Scope,
    environment: Environment,
    action: Action,
) -> AccessDecision:
    """唯一执行入口：拒绝统一映射到既有错误码。"""
    decision = await policy.authorize(actor, resource, scope, environment, action)
    if not decision.allowed:
        raise APIError(
            decision.code or AUTH_FORBIDDEN,
            decision.message or "无权限执行该操作",
            decision.http_status,
        )
    return decision