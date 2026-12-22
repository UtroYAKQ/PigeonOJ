"""题库模块请求 / 响应 Schema（docs/contracts.md §7）。"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.enums import ProblemScope, ProblemStatus, ProblemVisibility, TagStatus


def _clean_tag_names(names: list[str]) -> list[str]:
    """去空白、去重、保序；空白项剔除（docs/contracts.md §7.3）。"""
    cleaned: list[str] = []
    for raw in names:
        name = raw.strip()
        if name and name not in cleaned:
            cleaned.append(name)
    return cleaned


LanguageScope = Literal["default", "sql"] | Annotated[
    list[Literal["cpp17", "python3.12", "java21", "sqlite", "php8.3"]], Field(min_length=1, max_length=5),
    AfterValidator(lambda values: list(dict.fromkeys(values))),
]


class ProblemCreate(BaseModel):
    """创建题目：生命周期只允许从 draft 起步，发布走 POST /problems/{id}/publish。

    题面要素（题目背景 / 题面 / 输入说明 / 输出说明）均为必填；tags 为激活标签名（≤8）。
    全站题（无 org 上下文）仅 admin 可建；组织题经 /orgs/{org_id}/problems 创建，
    visibility 恒 org_visible；团队直建已移除——团队题目只来自引用（薄引用壳行）
    （docs/contracts.md §7 / orgs.md / teams.md）。
    """

    title: str = Field(min_length=1, max_length=255)
    background: str = Field(min_length=1)
    description: str = Field(min_length=1)
    input_description: str = Field(min_length=1)
    output_description: str = Field(min_length=1)
    # 题面说明（可选，Markdown，详情页渲染于题面最后）
    note: str | None = None
    solution: str | None = None
    tags: list[str] = Field(default_factory=list, max_length=8)
    visibility: ProblemVisibility = ProblemVisibility.PUBLIC
    allowed_languages: LanguageScope = 'default'
    time_limit_ms: int = Field(default=1000, ge=1, le=60000)
    memory_limit_mb: int = Field(default=256, ge=16, le=4096)
    # 难度分（手动填写；NULL=未评分；仅约束非负，不设上限）
    difficulty: int | None = Field(default=None, ge=0)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: list[str]) -> list[str]:
        return _clean_tag_names(value)


class ProblemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=255)
    background: str | None = Field(default=None, min_length=1)
    description: str | None = Field(default=None, min_length=1)
    input_description: str | None = None
    output_description: str | None = None
    # None = 不改动；"" = 清空
    note: str | None = None
    solution: str | None = None
    # None = 不改动标签关联；空数组 = 清空
    tags: list[str] | None = Field(default=None, max_length=8)
    visibility: ProblemVisibility | None = None
    allowed_languages: LanguageScope | None = None
    time_limit_ms: int | None = Field(default=None, ge=1, le=60000)
    memory_limit_mb: int | None = Field(default=None, ge=16, le=4096)
    # None = 不改动（沿用本 Schema 既有约定，暂不支持清空为未评分）
    difficulty: int | None = Field(default=None, ge=0)

    @field_validator("tags")
    @classmethod
    def normalize_tags(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _clean_tag_names(value)


class ProblemQuery(BaseModel):
    """题库列表查询（docs/contracts.md §1.3）。

    scope=all：题库中心，仅 published + public（组织题不进题库中心）；
    scope=mine：我的题目管理视图（须登录）——admin 见全量，其余用户见所在组织的
    组织题聚合 ∪ 本人创建的存量题；可叠加 status 过滤。
    mine=true（题库中心「我的」勾选，须登录）：仅本人已发布全站题（任意可见性，含私有已发布）。
    """

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    keyword: str | None = Field(default=None, max_length=128)
    tags: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(default_factory=list, max_length=20)
    scope: ProblemScope = ProblemScope.ALL
    status: ProblemStatus | None = None
    # 题库中心「我的」勾选：仅本人已发布（任意可见性）；仅 scope=all 分支生效
    mine: bool = False
    # 管理视图来源过滤（仅 scope=mine 生效）：solo=全站题 / org=组织题；缺省不过滤
    ownership: Literal["solo", "org"] | None = None
    # 难度分闭区间筛选（未评分题目不落在任何区间内）
    difficulty_min: int | None = Field(default=None, ge=0)
    difficulty_max: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_difficulty_range(self) -> ProblemQuery:
        if (
            self.difficulty_min is not None and self.difficulty_max is not None
            and self.difficulty_min > self.difficulty_max
        ):
            raise ValueError("difficulty_min 不能大于 difficulty_max")
        return self


class TestCaseItem(BaseModel):
    id: uuid.UUID | None = None
    name: str | None = Field(default=None, max_length=64)
    # PATCH 增量语义：None（字段缺省或显式 null）= 内容不变；字符串（含 ""）= 设置为该内容
    input: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    has_output: bool | None = None  # 明确声明 .out 存在性，兼容旧 PATCH 的 null=沿用
    expected_output: str | None = Field(default=None, max_length=8 * 1024 * 1024)
    sort_order: int = Field(default=0, ge=0)

    @property
    def includes_output(self) -> bool:
        """新建测试点的 .out 存在性。修改旧点时未提供内容仍保留原文件。"""
        return self.expected_output is not None if self.has_output is None else self.has_output

    @field_validator("input", "expected_output")
    @classmethod
    def content_bytes_limit(cls, value: str | None) -> str | None:
        if value is not None and len(value.encode("utf-8")) > 8 * 1024 * 1024:
            raise ValueError("测试点内容不能超过 8MB")
        return value


class TestCasesUpdate(BaseModel):
    cases: list[TestCaseItem] = Field(min_length=1, max_length=1000)


class TestCasesPatch(BaseModel):
    """增量更新暂存集（行不可变版本化，生效集在晋升前不受影响）：

    - upserts：带 id 为修改既有测试点（input / expected_output 缺省或 null = 内容不变，
      可仅改名或调序；传字符串则整体替换该侧内容，空字符串 = 显式清空——写入空对象；
      有效变更生成新版本行，origin_id 指回原行。has_output=False 表示移除输出文件，
      两侧同时清空时须显式传 has_output）。不带 id 为新增，允许空输入和可选输出。
    - delete_ids：目标状态中不含该点（旧行退役留档）；目标状态不允许为空
    - delete_ids 与 upserts 的 id 均须存在于当前目标视图（未知 id 返回 3001）
    """

    upserts: list[TestCaseItem] = Field(default_factory=list, max_length=1000)
    delete_ids: list[uuid.UUID] = Field(default_factory=list, max_length=1000)


class SampleItem(BaseModel):
    """展示样例（存 problems.samples JSONB；仅展示与自测，不参与判题）。

    explanation 为选填样例解释（Markdown，≤64KB；空 = 该组样例无解释）。
    """

    input: str = Field(default="")
    output: str | None = None
    explanation: str | None = None

    @field_validator("input", "output")
    @classmethod
    def content_bytes_limit(cls, value: str | None) -> str | None:
        if value is not None and len(value.encode("utf-8")) > 64 * 1024:
            raise ValueError("样例内容不能超过 64KB")
        return value

    @field_validator("explanation")
    @classmethod
    def explanation_bytes_limit(cls, value: str | None) -> str | None:
        if value is not None and value != "" and len(value.encode("utf-8")) > 64 * 1024:
            raise ValueError("样例解释不能超过 64KB")
        return value


class SamplesUpdate(BaseModel):
    samples: list[SampleItem] = Field(default_factory=list, max_length=10)


# ---- 标签管理（admin，docs/contracts.md §7.3） ----


class TagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    color: str | None = Field(default=None, max_length=16)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return value.strip()


class TagUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    color: str | None = Field(default=None, max_length=16)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        return None if value is None else value.strip()


class TagOut(BaseModel):
    """标签（管理端含 status；公开列表仅返回激活标签）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str | None
    status: TagStatus
    created_at: datetime


class TagPublic(BaseModel):
    """公开标签（仅 id/name/color，用于打标选择器与题库筛选）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: str | None


# ---- Response Schemas（统一 ORM 序列化） ----


class SampleOut(BaseModel):
    """展示样例输出（name 按序派生，不暴露内部 id）。

    explanation 为样例解释（空字符串 = 无解释，前端不渲染解释区块）。
    """

    name: str
    input: str
    output: str | None
    explanation: str = ""


class ProblemSummary(BaseModel):
    """题目列表项摘要（不含详情字段）。

    needs_reverification 仅 scope=mine 视图有意义（其他场景恒为 False）。
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    time_limit_ms: int
    memory_limit_mb: int
    status: ProblemStatus
    visibility: ProblemVisibility
    is_verified: bool
    created_at: datetime
    needs_reverification: bool = False
    # 难度分（NULL=未评分）；计数来自 problem_counters（API 层回填，无记录按 0）
    difficulty: int | None = None
    submission_count: int = 0
    accepted_count: int = 0
    # 当前用户作答状态（登录请求回填）：True=已通过 / False=已尝试未通过 / None=未提交过或未登录
    solved: bool | None = None
    # 标签列表（含 id/name/color，用于前端渲染彩色标签）
    tags: list[TagPublic] = Field(default_factory=list)


class AvailableBookmark(ProblemSummary):
    locked: Literal[False] = False


class LockedBookmark(BaseModel):
    id: uuid.UUID
    title: str
    locked: Literal[True] = True


BookmarkItem = AvailableBookmark | LockedBookmark


class TeamProblemSummary(ProblemSummary):
    """团队题库列表项（团队空间端点返回）：题目二元化后即真实题摘要，无额外引用字段。"""


class BookmarkStatus(BaseModel):
    """错题本收藏状态（GET/POST/DELETE /problems/{id}/bookmark）。"""

    bookmarked: bool


class TestCaseOut(BaseModel):
    """测试点输出（管理角色可见）。

    staged=true 表示当前返回的是暂存目标状态（存在未验证改动或尚未首验）；
    验题通过晋升后全部转为 staged=false。
    """

    id: str
    name: str | None
    sort_order: int
    input: str | None
    expected_output: str | None
    staged: bool = False


class TestCaseListOut(BaseModel):
    """题目测试点列表（独立管理端点 GET /problems/{id}/test-cases；仅题目管理者可读）。"""

    cases: list[TestCaseOut]
    updated_at: datetime | None = None


class TestCasesOut(BaseModel):
    """增量更新测试点响应：目标状态合并视图（PATCH /problems/{id}/test-cases）。"""

    cases: list[TestCaseOut]


class SpjUpdate(BaseModel):
    """特判程序源码（PUT /problems/{id}/spj；C++17 单文件，≤256KB UTF-8 字节）。"""

    code: str = Field(min_length=1)

    @field_validator("code")
    @classmethod
    def code_bytes_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 256 * 1024:
            raise ValueError("特判程序源码不能超过 256KB")
        return value


class SpjOut(BaseModel):
    """特判程序目标状态回读（暂存优先；code=None 表示目标状态无特判程序）。"""

    code: str | None = None
    staged: bool = False


class ProblemImportItemOut(BaseModel):
    """题目包导入单题结果（POST /admin/problems/import；docs/contracts.md §7.8）。

    status: published / draft / draft_spj / duplicate / skipped_spj /
    unsupported / failed.
    """

    title: str
    status: str
    problem_id: str | None = None
    message: str | None = None
    warnings: list[str] = Field(default_factory=list)


class ProblemImportResult(BaseModel):
    """题目包导入汇总（FPS / Polygon / Kattis-ICPC）。"""

    total_parsed: int
    imported: int
    truncated: bool
    format: str = "fps"
    results: list[ProblemImportItemOut]


# Backward-compatible names used by older imports/tests.
FpsImportItemOut = ProblemImportItemOut
FpsImportResult = ProblemImportResult


class ProblemDetail(BaseModel):
    """题目详情（描述、样例、标签等；**不含测试点**——测试点走独立管理端点）。

    `solution` 仅题目的管理者（admin 或创建者）返回。
    """

    model_config = ConfigDict(from_attributes=True)

    practice_team_id: uuid.UUID | None = None
    id: uuid.UUID
    title: str
    background: str
    description: str
    input_description: str | None
    output_description: str | None
    note: str | None = None
    solution: str | None = None
    time_limit_ms: int
    memory_limit_mb: int
    status: ProblemStatus
    visibility: ProblemVisibility
    is_verified: bool
    verified_by: uuid.UUID | None = None
    verified_at: datetime | None = None
    owner_id: uuid.UUID
    published_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    difficulty: int | None = None
    submission_count: int = 0
    accepted_count: int = 0
    samples: list[SampleOut] = Field(default_factory=list)
    tags: list[TagPublic] = Field(default_factory=list)
    can_manage: bool = False
    # 官方题解入口是否开放（比赛进行中由 ContestScopePolicy 收紧）
    can_view_editorial: bool = True
    needs_reverification: bool = False
    case_status: str | None = None
    samples_updated_at: datetime | None = None
    # SPJ 特判题标记（生效集特判程序非空；详情页展示「Special Judge」徽标，judge.md「SPJ 特判」）
    has_spj: bool = False
    allowed_languages: LanguageScope = 'default'
    pending_languages: LanguageScope | None = None
    has_sqlite_standard: bool = False


# ---- 验题相关 Response Schemas ----


class VerificationInviteLink(BaseModel):
    """验题邀请链接（token + 由 Redis TTL 推算的过期时间）。"""

    token: str
    expires_at: datetime


class VerificationInviteOut(BaseModel):
    """验题邀请详情。"""

    problem_id: str
    problem_title: str
    allowed_languages: LanguageScope = 'default'
    has_sqlite_standard: bool = False
    expires_at: datetime | None
    background: str
    description: str
    input_description: str | None
    output_description: str | None
    note: str | None = None
    tags: list[TagPublic] = Field(default_factory=list)
    time_limit_ms: int
    memory_limit_mb: int
    samples: list[SampleOut]


class VerificationInitOut(BaseModel):
    """发起验题响应（邀请模式下附邀请链接；无邀请时 invite 为 None）。"""

    verification_id: str
    invite: VerificationInviteLink | None = None

