"""社区模块请求 / 响应 Schema（docs/contracts.md §11）。"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.enums import CommentTargetType, SolutionStatus

# 评论目标白名单（community.md comments：一期开放 solution / plaza_post）
CommentTargetTypeLiteral = Literal["solution", "plaza_post"]


SOLUTION_CONTENT_MAX_BYTES = 65536  # 题解正文上限（与提交代码 64KB 对齐）
COMMENT_CONTENT_MAX_CHARS = 2000


def _validate_content_size(value: str) -> str:
    """题解正文 ≤64KB（UTF-8 字节口径，与提交代码上限一致）。"""
    if len(value.encode("utf-8")) > SOLUTION_CONTENT_MAX_BYTES:
        raise ValueError("题解正文不能超过 64KB")
    return value


class AuthorBrief(BaseModel):
    """作者摘要（题解 / 评论列表与详情公共）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nickname: str
    avatar_url: str | None = None


class ProblemBrief(BaseModel):
    """题目摘要（管理列表定位用）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str


class EditorialOut(BaseModel):
    """官方题解浏览视图（problems.solution 的展示端点，community.md「官方题解」）。"""

    solution: str | None
    can_manage: bool
    can_create_solution: bool


class SolutionCreate(BaseModel):
    """创建题解：无草稿态，创建即发布（community.md）。"""

    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("标题不能为空白")
        return title

    @field_validator("content")
    @classmethod
    def content_size(cls, value: str) -> str:
        return _validate_content_size(value)


class SolutionUpdate(BaseModel):
    """编辑题解（owner）：仅标题 / 正文；removed 态由服务层拒绝。"""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None, min_length=1)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        title = value.strip()
        if not title:
            raise ValueError("标题不能为空白")
        return title

    @field_validator("content")
    @classmethod
    def content_size(cls, value: str | None) -> str | None:
        return None if value is None else _validate_content_size(value)


class SolutionSummary(BaseModel):
    """题解列表项（列表不回传正文全文，excerpt 供卡片预览）。"""

    id: uuid.UUID
    problem_id: uuid.UUID
    author: AuthorBrief
    title: str
    excerpt: str
    status: SolutionStatus
    comment_count: int = 0
    created_at: datetime
    updated_at: datetime


class SolutionDetail(SolutionSummary):
    """题解详情（含正文全文与当前读取者的操作能力）。"""

    content: str
    can_view_comments: bool
    can_comment: bool
    can_report: bool
    can_edit: bool
    can_remove: bool


class CommentCreate(BaseModel):
    """发表评论 / 回复：parent_id 仅允许挂一级评论；reply_to_id 可点名同父回复下的一条回复。"""

    target_type: CommentTargetTypeLiteral
    target_id: uuid.UUID
    parent_id: uuid.UUID | None = None
    reply_to_id: uuid.UUID | None = None
    content: str = Field(min_length=1, max_length=COMMENT_CONTENT_MAX_CHARS)

    @field_validator("target_type")
    @classmethod
    def supported_target(cls, value: str) -> str:
        if value not in (CommentTargetType.SOLUTION, CommentTargetType.PLAZA_POST):
            raise ValueError("暂不支持该评论目标")
        return value


class CommentReplyTo(BaseModel):
    """被回复的回复摘要；目标软删后 author 置空并标记 is_deleted。"""

    id: uuid.UUID
    author: AuthorBrief | None = None
    is_deleted: bool = False


class CommentOut(BaseModel):
    """评论输出（软删占位：content / author 置空，行保留）。"""

    id: uuid.UUID
    parent_id: uuid.UUID | None
    reply_to: CommentReplyTo | None = None
    content: str | None
    author: AuthorBrief | None
    is_deleted: bool
    created_at: datetime
    # 仅一级评论携带：未删回复数与前 2 条预览（详情回复接口返回空）
    reply_count: int = 0
    replies: list["CommentOut"] = []


class ReportCreate(BaseModel):
    """举报创建（docs/contracts.md §11；仅支持题解、广场内容、评论）。"""

    target_type: Literal["solution", "plaza_post", "comment"]
    target_id: uuid.UUID
    reason: str = Field(min_length=1, max_length=1000)


class AdminSolutionStatusUpdate(BaseModel):
    """管理端题解下架 / 恢复（草稿不在此端点语义内）。"""

    status: Literal["published", "removed"]


class AdminCommentStatusUpdate(BaseModel):
    """管理端评论软删 / 恢复。"""

    is_deleted: bool


class CommentAdminOut(BaseModel):
    """评论管理上下文（举报定位：评论 → 所属题解 target_id）。"""

    id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    content: str | None
    is_deleted: bool
    created_at: datetime


# ---- 广场（community.md plaza_posts）----


class PlazaPostCreate(BaseModel):
    """发布广场内容：无草稿态，直接发布；标题与内容均必填，内容支持 Markdown。"""

    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str) -> str:
        title = value.strip()
        if not title:
            raise ValueError("标题不能为空白")
        return title

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("内容不能为空白")
        if len(value.encode("utf-8")) > SOLUTION_CONTENT_MAX_BYTES:
            raise ValueError("内容不能超过 64KB")
        return value


class PlazaPostUpdate(BaseModel):
    """编辑广场内容（owner）：字段可选；removed 态由服务层拒绝。"""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None

    @field_validator("title")
    @classmethod
    def strip_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        title = value.strip()
        if not title:
            raise ValueError("标题不能为空白")
        return title

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.strip():
            raise ValueError("内容不能为空白")
        if len(value.encode("utf-8")) > SOLUTION_CONTENT_MAX_BYTES:
            raise ValueError("内容不能超过 64KB")
        return value


class PlazaPostSummary(BaseModel):
    """广场列表项（说明截断摘要）。"""

    id: uuid.UUID
    author: AuthorBrief
    title: str
    description_excerpt: str
    status: str
    created_at: datetime
    updated_at: datetime


class PlazaPostDetail(PlazaPostSummary):
    """广场详情（含完整说明）。"""

    description: str | None


class AdminPlazaPostStatusUpdate(BaseModel):
    """管理端分享下架 / 恢复。"""

    status: Literal["published", "removed"]


class AdminPlazaPostOut(BaseModel):
    """广场内容管理列表项（正文不回传，预览走详情端点）。"""

    id: uuid.UUID
    author: AuthorBrief
    title: str
    excerpt: str
    status: str
    created_at: datetime
    updated_at: datetime


class AdminSolutionOut(BaseModel):
    """题解管理列表项（全状态；content 不回传，预览走详情端点）。"""

    id: uuid.UUID
    problem: ProblemBrief
    author: AuthorBrief
    title: str
    excerpt: str
    status: SolutionStatus
    comment_count: int = 0
    created_at: datetime
    updated_at: datetime

class AdminPlazaPostDetailOut(AdminPlazaPostOut):
    """广场内容管理详情（含完整说明，管理台与举报处理页共读）。"""

    description: str | None = None


class AdminSolutionDetailOut(AdminSolutionOut):
    """题解管理详情（含完整正文，管理台与举报处理页共读）。"""

    content: str
