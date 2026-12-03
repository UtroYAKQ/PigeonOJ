"""权限判定结果：动作拒绝 / 字段裁剪 / 入口隐藏共用同一结构。"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.exceptions import APIError, AUTH_FORBIDDEN
from app.services.access.actions import Action


@dataclass(frozen=True)
class AccessDecision:
    allowed: bool = True
    code: int = 0
    message: str = ""
    status_code: int = 403
    hidden_fields: frozenset[str] = frozenset()
    hidden_actions: frozenset[Action] = frozenset()

    def allows(self, action: Action) -> bool:
        return self.allowed and action not in self.hidden_actions

    def hides(self, field_name: str) -> bool:
        return field_name in self.hidden_fields

    @classmethod
    def deny(
        cls,
        code: int = AUTH_FORBIDDEN,
        message: str = "",
        status_code: int = 403,
    ) -> AccessDecision:
        return cls(
            allowed=False,
            code=code,
            message=message,
            status_code=status_code,
        )


async def require(
    policy: object,
    actor: object | None,
    resource: object,
    scope: object,
    action: Action,
) -> AccessDecision:
    """唯一抛错入口：拒绝统一映射到既有错误码，调用方不再自拼 code/HTTP 状态。"""
    decision = await policy.authorize(actor, resource, scope, action)
    if not decision.allowed:
        raise APIError(
            decision.code or AUTH_FORBIDDEN,
            decision.message or "无权限执行该操作",
            decision.status_code,
        )
    return decision