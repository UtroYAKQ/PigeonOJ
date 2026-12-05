"""社区域枚举。"""
from __future__ import annotations

from enum import StrEnum


class SolutionStatus(StrEnum):
    """用户题解状态（docs/contracts.md §11 solutions）：

    draft 仅作者可见；published 公开；removed 下架（作者删除或 admin 下架，
    作者与 admin 仍可读详情，恢复仅经 admin 端点）。
    """

    DRAFT = "draft"
    PUBLISHED = "published"
    REMOVED = "removed"


class CommentTargetType(StrEnum):
    """评论目标类型（docs/contracts.md §11 comments）；一期开放 solution / plaza_post。"""

    PROBLEM = "problem"
    SOLUTION = "solution"
    PLAZA_POST = "plaza_post"
    POST = "post"
    SUBMISSION = "submission"


class PlazaPostStatus(StrEnum):
    """广场内容状态：无草稿态，直接发布；下架后仅作者与 admin 可读。"""

    PUBLISHED = "published"
    REMOVED = "removed"
