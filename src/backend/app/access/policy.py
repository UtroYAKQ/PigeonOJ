"""策略契约、组合执行入口与作用域角色门。

- ResourcePolicy：资源自身规则，声明支持的动作集合并产出基础 Decision。
- ScopePolicy：作用域附加规则，只允许在基础 Decision 上收紧。
- PolicySet：资源策略 + 作用域策略链，未声明动作一律拒绝（fail-closed）。
- require：唯一拒绝入口，调用方不再自拼 code / HTTP 状态。
"""
from __future__ import annotations

import uuid
from dataclasses import replace
from typing import Protocol

from app.core.exceptions import APIError, AUTH_FORBIDDEN
from app.enums import RoleLevel
from app.access.context import (
    AccessRequest,
    Action,
    Actor,
    ScopeKind,
)
from app.access.decision import AccessDecision


class ResourcePolicy(Protocol):
    actions: frozenset[Action]

    async def authorize(self, request: AccessRequest) -> AccessDecision: ...


class ScopePolicy(Protocol):
    scope_kinds: frozenset[ScopeKind]

    async def apply(
        self, decision: AccessDecision, request: AccessRequest
    ) -> AccessDecision: ...


class PolicySet:
    """资源策略与作用域策略的组合；作用域收紧自动执行，调用点无法漏掉。"""

    def __init__(
        self, resource: ResourcePolicy, *scope_policies: ScopePolicy
    ) -> None:
        self._resource = resource
        self._scope_policies = scope_policies

    async def decide(self, request: AccessRequest) -> AccessDecision:
        try:
            action = Action(request.action)
        except ValueError:
            return AccessDecision.deny(message="未定义的操作")
        if action not in self._resource.actions:
            return AccessDecision.deny(message="未定义的操作")
        request = replace(request, action=action)
        decision = await self._resource.authorize(request)
        if not decision.allowed:
            return decision
        for policy in self._scope_policies:
            if request.scope.kind in policy.scope_kinds:
                decision = await policy.apply(decision, request)
        return decision


async def require(access: PolicySet, request: AccessRequest) -> AccessDecision:
    """唯一执行入口：拒绝统一映射到既有错误码。"""
    decision = await access.decide(request)
    if not decision.allowed:
        raise APIError(
            decision.code or AUTH_FORBIDDEN,
            decision.message or "无权限执行该操作",
            decision.http_status,
        )
    return decision


async def require_site_admin(actor: Actor) -> None:
    """站点管理员门（全局能力，不属于任何资源作用域）。"""
    if not actor.is_admin:
        raise APIError(AUTH_FORBIDDEN, "无权限：需要管理员角色", 403)


async def require_team_role(
    actor: Actor,
    team_id: uuid.UUID,
    *,
    level: str = RoleLevel.MEMBER,
) -> None:
    """团队作用域角色门：creator ⊇ admin ⊇ member。"""
    if await actor.has_team_roles(team_id, level=level):
        return
    message = {
        RoleLevel.CREATOR: "仅团队创建者可执行该操作",
        RoleLevel.ADMIN: "无权限管理该团队",
    }.get(level, "非团队成员")
    raise APIError(AUTH_FORBIDDEN, message, 403)


async def require_org_role(
    actor: Actor,
    org_id: uuid.UUID,
    *,
    level: str = RoleLevel.MEMBER,
) -> None:
    """组织作用域角色门：admin ⊇ member；站点 admin 视同组织管理员。"""
    if await actor.has_org_roles(org_id, level=level):
        return
    message = (
        "仅组织管理员可执行该操作"
        if level == RoleLevel.ADMIN
        else "非组织成员"
    )
    raise APIError(AUTH_FORBIDDEN, message, 403)