"""资源策略契约与注册表：每个资源一个 Policy，调用点只认 authorize。"""
from __future__ import annotations

from typing import Protocol

from app.services.access.actions import Action
from app.services.access.decision import AccessDecision


class AccessPolicy(Protocol):
    async def authorize(
        self,
        actor: object | None,
        resource: object,
        scope: object,
        action: Action,
    ) -> AccessDecision: ...


class PolicyRegistry:
    """资源类型 → Policy 映射；新增资源只注册，不在用例层加分支。"""

    def __init__(self) -> None:
        self._policies: dict[str, AccessPolicy] = {}

    def register(self, resource_type: str, policy: AccessPolicy) -> None:
        self._policies[resource_type] = policy

    def get(self, resource_type: str) -> AccessPolicy:
        try:
            return self._policies[resource_type]
        except KeyError as exc:
            raise LookupError(f"未注册资源策略：{resource_type}") from exc