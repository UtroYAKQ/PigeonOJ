"""题单模块请求 / 响应 Schema（docs/contracts.md §8）。"""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.enums import ProblemSetStatus, ProblemSetVisibility, SubmissionStatus


class ProblemSetCreate(BaseModel):
    """创建题单：全站题单 public/private（admin）；团队题单随 teams 模块开放。"""

    title: str = Field(min_length=1, max_length=128)
    description: str | None = None
    visibility: ProblemSetVisibility = ProblemSetVisibility.PUBLIC

    @model_validator(mode="after")
    def check_visibility(self) -> ProblemSetCreate:
        if self.visibility not in (
            ProblemSetVisibility.PUBLIC,
            ProblemSetVisibility.PRIVATE,
        ):
            raise ValueError("团队题单随 teams 模块开放")
        return self


class OrgProblemSetCreate(BaseModel):
    """创建组织预设题单（org_admin）：可见性恒 org_visible，无可见性入参。"""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)


class ProblemSetUpdate(BaseModel):
    """编辑题单元信息（title / description / visibility 全量语义：传即改，缺省不动）。"""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    visibility: ProblemSetVisibility | None = None

    @model_validator(mode="after")
    def check_visibility(self) -> ProblemSetUpdate:
        if (
            self.visibility is not None
            and self.visibility not in (
                ProblemSetVisibility.PUBLIC,
                ProblemSetVisibility.PRIVATE,
            )
        ):
            raise ValueError("团队题单随 teams 模块开放")
        return self


class ProblemSetItemsUpdate(BaseModel):
    """编排题目：全量替换题单内列表；同一题单内 problem_id 不得重复。"""

    model_config = ConfigDict(extra="forbid")

    items: list["ProblemSetItemIn"] = Field(default_factory=list, max_length=200)


class ProblemSetItemIn(BaseModel):
    problem_id: uuid.UUID
    sort_order: int = Field(default=0, ge=0)


class ProblemSetItemsArrange(BaseModel):
    """编排题目：分页整页批量提交（统一保存）。

    服务端按单事务应用：删除 removed → 当前页按 ordered 重排 → 追加 appended 到末尾。
    只影响当前页的相对顺序，不触碰其他页题目。
    """

    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    # 本页内移除的题目
    removed_problem_ids: list[uuid.UUID] = Field(default_factory=list)
    # 追加到题单末尾的新题
    appended_problem_ids: list[uuid.UUID] = Field(default_factory=list)
    # 本页保留题目的最终顺序（不含新增 / 已移除）
    ordered_problem_ids: list[uuid.UUID] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_unique_ids(self) -> ProblemSetItemsArrange:
        for name in (
            "removed_problem_ids",
            "appended_problem_ids",
            "ordered_problem_ids",
        ):
            values: list[uuid.UUID] = getattr(self, name)
            if len(set(values)) != len(values):
                raise ValueError("编排列表内题目重复")
        return self


class ProblemSetItemAdd(BaseModel):
    """编排增量：向题单末尾添加单题。"""

    model_config = ConfigDict(extra="forbid")

    problem_id: uuid.UUID


class ProblemSetItemMove(BaseModel):
    """编排增量：把单题移动到题单内指定位置（0-based，超出按边界收敛）。"""

    model_config = ConfigDict(extra="forbid")

    position: int = Field(ge=0)


class ProblemSetItemOut(BaseModel):
    """题单内题目项（题目元信息随行返回，供详情页直接渲染）。"""

    model_config = ConfigDict(from_attributes=True)

    problem_id: uuid.UUID
    title: str
    # 题目归属组织（NULL=全站题；前端据此选择组织题库 / 题库详情入口）
    org_id: uuid.UUID | None = None
    difficulty: int | None = None
    # 题目限制（详情页直接渲染，与题库列表口径一致）
    time_limit_ms: int
    memory_limit_mb: int
    # 当前用户作答状态（登录请求回填）：True=已通过 / False=已尝试未通过 / None=未提交过或未登录
    solved: bool | None = None
    # 团队题单中的练习次数；其他题单或当前不可访问的题目返回 None。
    submission_count: int | None = None
    accepted_count: int | None = None
    # 历史条目保留；不可用题目不再表现为普通可交题项。
    unavailable: bool = False
    # 当前上下文能否打开题面（管理员仍可读取有管理权限的历史归档题）。
    can_open: bool = True
    sort_order: int


class ProblemSetSummary(BaseModel):
    """题单列表项（题单中心 / 管理视图共用）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str | None = None
    visibility: ProblemSetVisibility
    status: ProblemSetStatus
    owner_id: uuid.UUID
    # 归属团队（管理视图区分全站题单 / 团队题单用；题单中心恒 NULL）
    team_id: uuid.UUID | None = None
    # 归属组织（组织预设题单；全站 / 团队题单为 NULL）
    org_id: uuid.UUID | None = None
    # 团队题单导入来源（复制快照溯源；读取时回填来源组织名）
    source_org_id: uuid.UUID | None = None
    source_set_id: uuid.UUID | None = None
    source_org_name: str | None = None
    item_count: int = 0
    created_at: datetime
    updated_at: datetime


class ProblemSetDetail(ProblemSetSummary):
    """题单详情：题目按 sort_order 展示（刷题不强制按序完成）。"""

    items: list[ProblemSetItemOut] = Field(default_factory=list)
    # 题单内全部题目 id（分页时仍返回全量，供编排候选去重 / 前端判断已选）
    item_ids: list[uuid.UUID] = Field(default_factory=list)
    # 分页统计：题单内题目总数 / 当前用户已解数
    items_total: int = 0
    solved_count: int = 0
    page: int = 1
    page_size: int = 20
    can_manage: bool = False
    # 创建人昵称（详情页展示；列表不携带）
    owner_name: str = ""


class TeamSetBoardProblem(BaseModel):
    """团队题单排行榜列：题单内单个题目（列头按 order 递增 1..N）。"""

    problem_id: uuid.UUID
    title: str
    # 题目在题单内的展示序号（1-based，按 sort_order）
    order: int


class TeamSetBoardMember(BaseModel):
    """团队题单排行榜行：单个成员的总分与各题最高分。

    scores 与 TeamSetBoardOut.problems 顺序一一对应，避免每格重复 problem_id。
    """

    rank: int
    user_id: uuid.UUID
    nickname: str
    # 该成员在题单内各题最高分之和
    total_score: int
    # 按题单顺序排列的各题最高分；未提交为 None
    scores: list[int | None] = Field(default_factory=list)


class TeamSetBoardOut(BaseModel):
    """团队题单排行榜（团队成员可见）：成员按总分排行，其后逐题展示各题最高分。

    与题单提交记录同口径（练习提交、排除比赛 / 验题），只统计当前在册成员。
    """

    set_id: uuid.UUID
    team_id: uuid.UUID
    problem_count: int
    problems: list[TeamSetBoardProblem] = Field(default_factory=list)
    rows: list[TeamSetBoardMember] = Field(default_factory=list)
    total: int
    page: int
    page_size: int


class TeamSetSubmissionItem(BaseModel):
    """团队题单提交记录行（团队管理者可见，含提交人昵称与题目标题）。"""

    id: uuid.UUID
    user_id: uuid.UUID
    nickname: str
    avatar_url: str | None = None
    problem_id: uuid.UUID
    problem_title: str
    # 题目在题单内的展示序号（1-based，按 sort_order）
    problem_order: int | None = None
    language: str
    status: SubmissionStatus
    score: int
    time_used_ms: int | None = None
    memory_used_kb: int | None = None
    created_at: datetime


class ProblemSetSubmissionCreate(BaseModel):
    """题单内交题（POST /problem-sets/{id}/problems/{pid}/submissions）。

    problem_id 由路径提供（且必须属于该题单）；代码上限与练习提交一致（64KB UTF-8 字节）。
    """

    language: str = Field(max_length=32)
    code: str = Field(min_length=1, max_length=65536)

    @field_validator("code")
    @classmethod
    def code_bytes_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 64 * 1024:
            raise ValueError("代码不能超过 64KB")
        return value
