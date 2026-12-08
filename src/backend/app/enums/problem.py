"""题库域枚举。"""
from __future__ import annotations

from enum import StrEnum


class ProblemStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class ProblemVisibility(StrEnum):
    """题目可见性（docs/contracts.md §7 可见性两分支）：题目二元化后仅全站 / 组织两种。

    全站题目（org_id 均 NULL）：private / public；
    组织题目（org_id 非空）：org_visible（组织成员全员可见可编辑）。
    团队题库不产生独立题目，仅引用真实题（team_problem_refs），无团队可见性。
    """

    PRIVATE = "private"
    PUBLIC = "public"
    ORG_VISIBLE = "org_visible"


class ProblemScope(StrEnum):
    ALL = "all"
    MINE = "mine"


class TagStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class VerificationStatus(StrEnum):
    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"


class ImportStatus(StrEnum):
    """Problem package import item status (schemas/problem.py ProblemImportItemOut,
    docs/contracts.md §7.8）。"""

    PUBLISHED = "published"
    DRAFT = "draft"
    DRAFT_SPJ = "draft_spj"
    DUPLICATE = "duplicate"
    SKIPPED_SPJ = "skipped_spj"
    UNSUPPORTED = "unsupported"
    FAILED = "failed"


class CaseStatus(StrEnum):
    """测试点集合状态（problems.case_status 缓存列）。

    由 active_case_ids / pending_case_ids / pending_verified 推导
    。
    """

    EMPTY = "empty"
    TO_VERIFY = "to_verify"
    TO_REVERIFY = "to_reverify"
    VERIFIED = "verified"  # 已通过验题、待显式应用
    OK = "ok"


class ProblemSetStatus(StrEnum):
    """题单生命周期（docs/contracts.md §8）：不做物理删除，下线即归档。"""

    ACTIVE = "active"
    ARCHIVED = "archived"


class ProblemSetVisibility(StrEnum):
    """题单可见性：

    全站题单 public / private；团队题单恒 team_visible（全队成员可见）；
    组织题单恒 org_visible（组织成员可见）。
    """

    PUBLIC = "public"
    PRIVATE = "private"
    TEAM_VISIBLE = "team_visible"
    ORG_VISIBLE = "org_visible"
