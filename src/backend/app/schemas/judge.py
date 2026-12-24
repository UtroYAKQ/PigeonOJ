"""判题模块请求模型（docs/contracts.md §10）。题库 Schema 在 problems 模块。"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.enums import RuleType, SubmissionStatus, SubmitType
from app.schemas.admin import SandboxNodeOut


class CaseResultRow(BaseModel):
    """逐测试点结果落库行：rpc/judge_jobs 构造 → repositories/judge 批量 upsert。

    字段与 SubmissionTestCaseResult ORM 列一一对应，替代裸 dict 直插，
    避免 typo 仅能运行时暴露。
    """

    submission_id: uuid.UUID
    test_case_id: uuid.UUID
    status: str
    time_used_ms: int
    memory_used_kb: int | None
    score: int
    output: str
    message: str | None


class VerifyRequest(BaseModel):
    """POST /problems/{id}/verify 的双模式请求体：

    - 发起验题（题目管理角色）：invite_expires_hours 传值则生成链接邀请；
      不传则创建空白 pending 记录（出题人 / 管理角色自行验题）
    - 提交验题代码：code + language（+ invite_token，凭邀请链接时）
    """

    invite_expires_hours: int | None = Field(default=None, ge=1, le=24 * 30)
    invite_token: str | None = Field(default=None, max_length=64)
    code: str | None = Field(default=None, min_length=1, max_length=65536)
    language: str | None = Field(default=None, max_length=32)

    @field_validator("code")
    @classmethod
    def code_bytes_limit(cls, value: str | None) -> str | None:
        if value is not None and len(value.encode("utf-8")) > 64 * 1024:
            raise ValueError("代码不能超过 64KB")
        return value

    @model_validator(mode="after")
    def check_mode(self) -> "VerifyRequest":
        if self.code is not None:
            if not self.language:
                raise ValueError("提交验题代码时必须指定语言")
            return self
        return self


class SubmissionCreate(BaseModel):
    """练习提交；比赛 / 验题提交的上下文均由服务端推导，不信任客户端传入。"""

    problem_id: uuid.UUID
    language: str
    code: str = Field(min_length=1, max_length=65536)

    @field_validator("code")
    @classmethod
    def code_bytes_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 64 * 1024:
            raise ValueError("代码不能超过 64KB")
        return value


class SubmissionQuery(BaseModel):
    """提交历史查询（本人数据，WHERE user_id = ?）。"""

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    problem_id: uuid.UUID | None = None
    status: SubmissionStatus | None = None


# ---- Response Schemas（统一 ORM 序列化） ----


class SubmissionSummary(BaseModel):
    """提交列表项摘要。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    problem_id: uuid.UUID
    language: str
    submit_type: SubmitType
    contest_phase: str | None = None
    homework_id: uuid.UUID | None = None
    is_late: bool = False
    # 提交来源上下文（与 submit_type 正交，docs/contracts.md §10）
    context_type: str = "global"
    context_org_id: uuid.UUID | None = None
    context_team_id: uuid.UUID | None = None
    status: SubmissionStatus
    # 赛制计分（docs/contracts.md §10.5）：ACM 二值（AC=满分否则 0）；
    # IOI / 练习 / 验题 = 通过测试点比例部分计分
    score: int
    time_used_ms: int | None
    memory_used_kb: int | None
    created_at: datetime


@dataclass(frozen=True)
class SubmissionBrief:
    """提交最小信息（跨域只读鉴权用，不含代码 / 结果）。"""

    id: uuid.UUID
    user_id: uuid.UUID
    problem_id: uuid.UUID
    submit_type: SubmitType
    contest_id: uuid.UUID | None
    context_type: str
    context_team_id: uuid.UUID | None


@dataclass(frozen=True)
class TeamSetSubmissionRow:
    """团队题单提交记录行（判题域内部只读 DTO，供题单域装配，不直接对外）。"""

    id: uuid.UUID
    user_id: uuid.UUID
    nickname: str
    avatar_url: str | None
    problem_id: uuid.UUID
    language: str
    status: SubmissionStatus
    score: int
    time_used_ms: int | None
    memory_used_kb: int | None
    created_at: datetime


class ProblemSubmissionItem(BaseModel):
    """题目管理视角的提交列表项（题目管理角色可见全员提交，含提交人昵称）。"""

    can_view_code: bool = False
    id: uuid.UUID
    user_id: uuid.UUID
    nickname: str
    language: str
    submit_type: SubmitType
    status: SubmissionStatus
    score: int
    time_used_ms: int | None
    memory_used_kb: int | None
    created_at: datetime


class AdminSubmissionItem(BaseModel):
    """全站提交面板条目（admin 专用：跨题目 / 跨用户，附题目标题与题目归属）。"""

    id: uuid.UUID
    problem_id: uuid.UUID
    problem_title: str | None = None
    contest_title: str | None = None
    rule_type: RuleType | None = None
    contest_phase: str | None
    homework_title: str | None
    is_late: bool
    # 历史字段名，实际表示提交来源
    problem_scope: Literal["global", "team", "org", "personal"] = "global"
    team_name: str | None = None
    org_name: str | None = None
    user_id: uuid.UUID
    nickname: str
    language: str
    submit_type: SubmitType
    status: SubmissionStatus
    score: int
    time_used_ms: int | None
    memory_used_kb: int | None
    created_at: datetime


class SubmissionDetail(BaseModel):
    """提交详情（含代码和测试点结果）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    problem_id: uuid.UUID
    problem_title: str | None = None
    locked: bool = False
    user_id: uuid.UUID
    nickname: str | None = None
    language: str
    submit_type: SubmitType
    contest_phase: str | None = None
    homework_id: uuid.UUID | None = None
    is_late: bool = False
    # 提交来源上下文（与 submit_type 正交，docs/contracts.md §10）
    context_type: str = "global"
    context_org_id: uuid.UUID | None = None
    context_team_id: uuid.UUID | None = None
    # 赛制快照（创建时落库）：ACM 二值分前端不展示为 IOI 分数
    rule_type: RuleType | None = None
    code: str
    status: SubmissionStatus
    score: int
    time_used_ms: int | None
    memory_used_kb: int | None
    error_message: str | None
    created_at: datetime


class TestCaseResult(BaseModel):
    """单个测试点结果。"""

    id: uuid.UUID
    case_name: str | None
    status: SubmissionStatus
    time_used_ms: int | None
    memory_used_kb: int | None
    score: int | None
    # 兼容字段：运行输出不再保存/回传，恒为 None（docs/contracts.md §10.2）
    output: str | None = None
    # SPJ 判定信息（特判程序输出，如 "wrong answer expected 3, found 4"；非 SPJ 为 None）
    message: str | None = None


class SubmissionDetailOut(SubmissionDetail):
    """提交详情响应：详情字段 + 逐测试点明细。"""

    cases: list[TestCaseResult] = []


class SubmissionStatusOut(BaseModel):
    status: SubmissionStatus


class SubmissionCreatedResponse(BaseModel):
    """提交创建响应。"""

    submission_id: str
    status: SubmissionStatus


class SelfTestRequest(BaseModel):
    """用户自测请求（POST /problems/{id}/run-code；单次运行，无测试点管理）。

    input 为自定义 stdin（可空）；代码上限与提交一致（64KB UTF-8 字节）。
    """

    language: str = Field(max_length=32)
    code: str = Field(min_length=1, max_length=65536)
    input: str | None = Field(default=None, max_length=65536)

    invite_token: str | None = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")

    @field_validator("code")
    @classmethod
    def code_bytes_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 64 * 1024:
            raise ValueError("代码不能超过 64KB")
        return value

    @field_validator("input")
    @classmethod
    def input_bytes_limit(cls, value: str | None) -> str | None:
        if value is not None and len(value.encode("utf-8")) > 64 * 1024:
            raise ValueError("输入不能超过 64KB")
        return value


class SelfTestResultOut(BaseModel):
    """用户自测结果：程序 stdout 与运行元信息（无比对、不计分、不落库）。"""

    status: str
    output: str
    error_message: str | None = None
    time_used_ms: int
    memory_used_kb: int | None = None


class SandboxHealthOut(BaseModel):
    """沙箱节点健康（GET /sandbox/health；节点状态来自网关注册表）。"""

    nodes: list[SandboxNodeOut] = []
