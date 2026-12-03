"""资源访问作用域：同一资源在不同入口（题库 / 组织 / 团队 / 比赛 / 题单 / 个人）判定不同。

只表达"在哪"，不携带时间 / 比赛状态 / 门控结果——那些属于 Environment。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum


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