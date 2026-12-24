"""权限上下文值对象：Actor / Scope / Environment / Action / AccessRequest。

这些是判定的输入，全部不可变；策略只读它们，不反向依赖业务服务。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Literal

from app.enums import RoleCode, RoleLevel
from app.access.ports import GlobalRolePort, OrgRolePort, TeamRolePort

# 已通过的作用域门控（由题单 / 比赛 / 团队等上下文校验后置位）
GATE_VISIBILITY = "visibility"
GATE_ORG = "org_gate"


def team_level(codes: set[str]) -> str | None:
    """团队角色码 → 层级（creator ⊃ admin ⊃ member），供展示与门控共用。"""
    if RoleCode.TEAM_CREATOR in codes:
        return RoleLevel.CREATOR
    if RoleCode.TEAM_ADMIN in codes:
        return RoleLevel.ADMIN
    if RoleCode.TEAM_MEMBER in codes:
        return RoleLevel.MEMBER
    return None


def org_level(codes: set[str]) -> str | None:
    """组织角色码 → 层级（admin ⊃ member），供展示与门控共用。"""
    if RoleCode.ORG_ADMIN in codes:
        return RoleLevel.ADMIN
    if RoleCode.ORG_MEMBER in codes:
        return RoleLevel.MEMBER
    return None


def team_role_allows(codes: set[str], level: str) -> bool:
    """团队层级判定：creator ⊇ admin ⊇ member（唯一口径）。"""
    if level == RoleLevel.CREATOR:
        return RoleCode.TEAM_CREATOR in codes
    if level == RoleLevel.ADMIN:
        return bool({RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN} & codes)
    if level != RoleLevel.MEMBER:
        return False
    return bool(
        {RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER} & codes
    )


def org_role_allows(codes: set[str], level: str) -> bool:
    """组织层级判定：admin ⊇ member。"""
    if level == RoleLevel.ADMIN:
        return RoleCode.ORG_ADMIN in codes
    return level == RoleLevel.MEMBER and bool({RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER} & codes)


SubmissionScope = Literal["own", "all", "denied"]


class Action(StrEnum):
    """策略输入的请求级动作；VIEW_EDITORIAL 仅作入口可见性动作，不参与资源授权。"""

    VIEW = "view"
    LIST = "list"
    MANAGE = "manage"
    MODERATE = "moderate"
    CONTROL = "control"
    APPLY = "apply"
    REFERENCE = "reference"
    SUBMIT = "submit"
    RUN = "run"
    REGISTER = "register"
    EDIT_REGISTRATION = "edit_registration"
    VIEW_EDITORIAL = "view_editorial"
    VIEW_PROBLEMS = "view_problems"
    VIEW_SUBMISSIONS = "view_submissions"


class Capability(StrEnum):
    """策略输出：Actor 在资源上的资格。"""

    MANAGE = "manage"
    SUBMIT = "submit"
    UPSOLVE = "upsolve"
    PRE_TEST = "pre_test"
    VIEW_ALL_PROBLEMS = "view_all_problems"
    VIEW_ALL_SUBMISSIONS = "view_all_submissions"


class AccessField(StrEnum):
    """可被作用域策略裁剪的响应字段。"""

    TAGS = "tags"


class ScopeKind(StrEnum):
    GLOBAL = "global"
    CONTEST = "contest"


@dataclass(frozen=True)
class Scope:
    """资源作用域（kind + id）；新增作用域时在此扩展工厂与 ScopePolicy。"""

    kind: ScopeKind = ScopeKind.GLOBAL
    id: uuid.UUID | None = None

    @classmethod
    def site(cls) -> Scope:
        return cls(ScopeKind.GLOBAL)

    @classmethod
    def contest(cls, contest_id: uuid.UUID) -> Scope:
        return cls(ScopeKind.CONTEST, contest_id)


@dataclass(frozen=True)
class ContestState:
    state: str
    registered: bool = False
    frozen: bool = False
    invite_granted: bool = False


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
        invite_granted: bool = False,
    ) -> Environment:
        return cls(
            now=now,
            contest=ContestState(
                state=str(state),
                registered=registered,
                frozen=frozen,
                invite_granted=invite_granted,
            ),
        )


@dataclass(frozen=True, eq=False)
class Actor:
    """请求主体：角色关系只经端口查询，请求内按作用域缓存。"""

    user: object | None = None
    is_admin: bool = False
    global_roles: GlobalRolePort | None = field(default=None, repr=False)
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
    def anonymous(cls) -> Actor:
        """匿名主体：不装配任何端口，角色查询恒为否。"""
        return cls()

    @classmethod
    async def load(
        cls,
        user: object | None,
        *,
        global_roles: GlobalRolePort,
        team_roles: TeamRolePort | None = None,
        org_roles: OrgRolePort | None = None,
    ) -> Actor:
        """装配 Actor；global_roles 必填，team/org 端口按需提供。

        未装配的端口一旦被查询会抛 RuntimeError，而不是静默降权。
        """
        if user is None:
            return cls(
                global_roles=global_roles,
                team_roles=team_roles,
                org_roles=org_roles,
            )
        codes = set(await global_roles.global_role_codes(user.id))
        return cls(
            user=user,
            is_admin=RoleCode.ADMIN in codes,
            global_roles=global_roles,
            team_roles=team_roles,
            org_roles=org_roles,
        )

    async def team_role_codes(self, team_id: uuid.UUID) -> frozenset[str]:
        if self.user is None:
            return frozenset()
        if self.team_roles is None:
            raise RuntimeError("Actor 未装配 TeamRolePort，无法查询团队角色")
        cached = self._team_cache.get(team_id)
        if cached is not None:
            return cached
        codes = frozenset(
            await self.team_roles.team_role_codes(self.user.id, team_id)
        )
        self._team_cache[team_id] = codes
        return codes

    async def has_team_roles(
        self, team_id: uuid.UUID, *, level: str = RoleLevel.MEMBER
    ) -> bool:
        if self.user is None:
            return False
        codes = await self.team_role_codes(team_id)
        return team_role_allows(set(codes), level)

    async def org_role_codes(self, org_id: uuid.UUID) -> frozenset[str]:
        if self.user is None:
            return frozenset()
        if self.org_roles is None:
            raise RuntimeError("Actor 未装配 OrgRolePort，无法查询组织角色")
        cached = self._org_cache.get(org_id)
        if cached is not None:
            return cached
        codes = frozenset(
            await self.org_roles.org_role_codes(self.user.id, org_id)
        )
        self._org_cache[org_id] = codes
        return codes

    async def has_org_roles(
        self,
        org_id: uuid.UUID,
        *,
        level: str = RoleLevel.MEMBER,
        include_site_admin: bool = True,
    ) -> bool:
        """组织角色判定；站点 admin 默认视同拥有全部组织权限（docs/contracts.md §5.4）。"""
        if level not in (RoleLevel.ADMIN, RoleLevel.MEMBER):
            return False
        if include_site_admin and self.is_admin:
            return True
        if self.user is None:
            return False
        codes = await self.org_role_codes(org_id)
        return org_role_allows(set(codes), level)

    async def org_ids_with_roles(self, codes: set[str]) -> frozenset[uuid.UUID]:
        if self.user is None:
            return frozenset()
        if self.org_roles is None:
            raise RuntimeError("Actor 未装配 OrgRolePort，无法批量查询组织角色")
        key = tuple(sorted(codes))
        cached = self._org_ids_cache.get(key)
        if cached is not None:
            return cached
        org_ids = frozenset(
            await self.org_roles.org_ids_with_roles(self.user.id, set(codes))
        )
        self._org_ids_cache[key] = org_ids
        return org_ids


@dataclass(frozen=True)
class AccessRequest:
    """一次授权的完整输入：Subject × Resource × Action × Scope × Environment。"""

    actor: Actor
    resource: object
    action: Action
    scope: Scope = field(default_factory=Scope.site)
    environment: Environment = field(default_factory=Environment.empty)