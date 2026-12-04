"""权限判定结果：动作拒绝 / 能力 / 字段与入口隐藏共用一个不可变结构。"""
from __future__ import annotations

from dataclasses import dataclass, replace

from app.core.exceptions import AUTH_FORBIDDEN
from app.access.context import AccessField, Action, Capability


@dataclass(frozen=True)
class AccessDecision:
    allowed: bool = True
    code: int = 0
    message: str = ""
    http_status: int = 403
    capabilities: frozenset[Capability] = frozenset()
    hidden_fields: frozenset[AccessField] = frozenset()
    hidden_actions: frozenset[Action] = frozenset()

    def can(self, capability: Capability) -> bool:
        return capability in self.capabilities

    def entry_visible(self, action: Action) -> bool:
        """入口是否可见（展示语义）；资源授权必须经 PolicySet.decide / require。"""
        return self.allowed and action not in self.hidden_actions

    def hides(self, field: AccessField) -> bool:
        return field in self.hidden_fields

    def tighten(
        self,
        *,
        capabilities: frozenset[Capability] | None = None,
        hidden_fields: frozenset[AccessField] = frozenset(),
        hidden_actions: frozenset[Action] = frozenset(),
    ) -> AccessDecision:
        """作用域策略只允许收紧：能力求交、隐藏集合求并，绝不扩大权限。"""
        next_capabilities = self.capabilities
        if capabilities is not None:
            next_capabilities = self.capabilities & capabilities
        return replace(
            self,
            capabilities=next_capabilities,
            hidden_fields=self.hidden_fields | hidden_fields,
            hidden_actions=self.hidden_actions | hidden_actions,
        )

    @classmethod
    def deny(
        cls,
        code: int = AUTH_FORBIDDEN,
        message: str = "",
        http_status: int = 403,
    ) -> AccessDecision:
        return cls(
            allowed=False,
            code=code,
            message=message,
            http_status=http_status,
        )