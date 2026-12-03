"""权限上下文值对象：Subject(Actor) / Scope / Environment / Action / Capability。

这些是判定的输入，全部不可变（Actor 的角色缓存除外）；策略只读它们，不反向依赖业务服务。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependency import is_admin
from app.services.ports import OrgRolePort, TeamRolePort

# 已通过的作用域门控（由题单 / 比赛 / 团队等上下文校验后置位）
GATE_VISIBILITY = "visibility"
GATE_ORG = "org_gate"


class Action(StrEnum):
    VIEW = "view"
    LIST = "list"
    CREATE = "create"
    MANAGE = "manage"
    SUBMIT = "submit"
    BOOKMARK = "bookmark"
    COMMENT = "comment"
    VIEW_EDITORIAL = "view_editorial"
    EXPORT = "export"


class Capability(StrEnum):
    MANAGE = "manage"
    EDIT = "edit"
    DELETE = "delete"
    SUBMIT = "submit"
    VERIFY = "verify"


class ScopeKind(StrEnum):
    GLOBAL = "global"
    ORG = "org"
    TEAM = "team"
    CONTEST = "contest"
    PROBLEM_SET = "problem_set"
    PERSONAL = "personal"


@dataclass(frozen=True)
class Scope:
    kind: ScopeKind = ScopeKind.GLOBAL
    id: uuid.UUID | None = None

    @classmethod
    def site(cls) -> Scope:
        return cls(ScopeKind.GLOBAL)

    @classmethod
    def org(cls, org_id: uuid.UUID) -> Scope:
        return cls(ScopeKind.ORG, org_id)

    @classmethod
    def team(cls, team_id: uuid.UUID) -> Scope:
        return cls(ScopeKind.TEAM, team_id)

    @classmethod
    def contest(cls, contest_id: uuid.UUID) -> Scope:
        return cls(ScopeKind.CONTEST, contest_id)

    @classmethod
    def problem_set(cls, set_id: uuid.UUID) -> Scope:
        return cls(ScopeKind.PROBLEM_SET, set_id)

    @classmethod
    def personal(cls, user_id: uuid.UUID) -> Scope:
        return cls(ScopeKind.PERSONAL, user_id)


@dataclass(frozen=True)
class ContestState:
    state: str
    registered: bool = False
    frozen: bool = False


@dataclass(frozen=True)
class Environment:
    now: datetime | None = None
    contest: ContestState | None = None
    gates: frozenset[str] = frozenset()

    @classmethod
    def empty(cls) -> Environment:
        return cls()

    @classmethod
    def for_contest(
        cls,
        state: object,
        *,
        now: datetime | None = None,
        registered: bool = False,
        frozen: bool = False,
    ) -> Environment:
        return cls(
            now=now,
            contest=ContestState(
                state=str(state),
                registered=registered,
                frozen=frozen,
            ),
        )

    @classmethod
    def with_gates(cls, *gates: str) -> Environment:
        return cls(gates=frozenset(gates))


@dataclass(frozen=True, eq=False)
class Actor:
    user: object | None = None
    is_admin: bool = False
    team_roles: TeamRolePort | None = field(default=None, repr=False)
    org_roles: OrgRolePort | None = field(default=None, repr=False)
    _team_cache: dict[uuid.UUID, frozenset[str]] = field(
        default_factory=dict, repr=False
    )
    _org_cache: dict[uuid.UUID, frozenset[str]] = field(
        default_factory=dict, repr=False
    )
    _org_ids_cache: dict[tuple[str, ...], frozenset[uuid.UUID]] = field(
        default_factory=dict, repr=False
    )

    @classmethod
    async def load(
        cls,
        db: AsyncSession,
        user: object | None,
        *,
        team_roles: TeamRolePort | None = None,
        org_roles: OrgRolePort | None = None,
    ) -> Actor:
        if user is None:
            return cls(user=None, team_roles=team_roles, org_roles=org_roles)
        return cls(
            user=user,
            is_admin=await is_admin(db, user),
            team_roles=team_roles,
            org_roles=org_roles,
        )

    async def team_role_codes(self, team_id: uuid.UUID) -> frozenset[str]:
        if self.user is None or self.team_roles is None:
            return frozenset()
        cached = self._team_cache.get(team_id)
        if cached is not None:
            return cached
        codes = frozenset(
            await self.team_roles.team_role_codes(self.user.id, team_id)
        )
        self._team_cache[team_id] = codes
        return codes

    async def has_team_roles(
        self, team_id: uuid.UUID, *, level: str = "member"
    ) -> bool:
        if self.user is None or self.team_roles is None:
            return False
        return await self.team_roles.has_team_roles(self.user, team_id, level=level)

    async def org_role_codes(self, org_id: uuid.UUID) -> frozenset[str]:
        if self.user is None or self.org_roles is None:
            return frozenset()
        cached = self._org_cache.get(org_id)
        if cached is not None:
            return cached
        codes = frozenset(
            await self.org_roles.org_role_codes(self.user.id, org_id)
        )
        self._org_cache[org_id] = codes
        return codes

    async def org_ids_with_roles(self, codes: set[str]) -> frozenset[uuid.UUID]:
        if self.user is None or self.org_roles is None:
            return frozenset()
        key = tuple(sorted(codes))
        cached = self._org_ids_cache.get(key)
        if cached is not None:
            return cached
        org_ids = frozenset(
            await self.org_roles.org_ids_with_roles(self.user.id, set(codes))
        )
        self._org_ids_cache[key] = org_ids
        return org_ids