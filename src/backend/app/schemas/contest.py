"""比赛模块请求 / 响应 Schema（docs/contracts.md §9）。"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.access import SubmissionScope
from app.enums import (
    ContestStatus, ContestType, ContestVisibility, RegistrationStatus, RuleType, SubmissionStatus,
)


def _aware(value: datetime) -> datetime:
    """naive 输入按 UTC 归一（与 service 层口径一致）。"""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class ContestProblemIn(BaseModel):
    """比赛题目编排项（letter 按顺序自动分配；score 为 IOI 单题分值）。"""

    problem_id: uuid.UUID
    score: int = Field(default=0, ge=0)


IdentifierPrompt = Annotated[str, StringConstraints(strip_whitespace=True, max_length=256, pattern=r"^[^\x00-\x1f\x7f]*$")]
ParticipantIdentifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[^\x00-\x1f\x7f]+$")]


class ContestRegistrationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    participant_identifier: ParticipantIdentifier | None = None


class RegistrationIdentifierIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    participant_identifier: ParticipantIdentifier


class ContestCreate(BaseModel):
    """创建比赛（全站公开赛；团队赛随 teams 模块开放）。"""

    title: str = Field(min_length=1, max_length=128)
    description: str | None = None
    identifier_prompt: IdentifierPrompt | None = None
    # 比赛头像 URL（经 /files/upload/image 上传后的公开地址；≤512）
    logo: str | None = Field(default=None, max_length=512)
    rule_type: RuleType
    visibility: ContestVisibility = ContestVisibility.LISTED
    start_time: datetime
    end_time: datetime
    register_start_time: datetime
    register_end_time: datetime
    # 封榜时间（绝对时刻；NULL = 不封榜；服务层校验 start < freeze_time <= end）
    freeze_time: datetime | None = None
    problems: list[ContestProblemIn] = Field(default_factory=list, max_length=26)

    @model_validator(mode="after")
    def check_times(self) -> ContestCreate:
        if self.start_time >= self.end_time:
            raise ValueError("结束时间必须晚于开始时间")
        if self.register_start_time > self.register_end_time:
            raise ValueError("报名开始时间不能晚于报名截止时间")
        if self.register_end_time > self.end_time:
            raise ValueError("报名截止不能晚于比赛结束")
        if self.freeze_time is not None and not (
            self.start_time < _aware(self.freeze_time) <= self.end_time
        ):
            raise ValueError("封榜时间必须晚于开始时间且不晚于结束时间")
        return self


class ContestUpdate(BaseModel):
    """编辑比赛（缺省不动；problems 传即全量重排；时间合法性在服务层对合并值校验）。

    赛时守卫：比赛开始后（status != scheduled）结构性字段被服务层拒绝（3002）——
    赛中调整走受控端点（公告 / 延时 / 封榜时间）。
    """

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    identifier_prompt: IdentifierPrompt | None = None
    logo: str | None = Field(default=None, max_length=512)
    rule_type: RuleType | None = None
    visibility: ContestVisibility | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    register_start_time: datetime | None = None
    register_end_time: datetime | None = None
    # 封榜时间（绝对时刻；缺省 = 不改动，显式 null = 取消封榜）
    freeze_time: datetime | None = Field(default=None)
    problems: list[ContestProblemIn] | None = Field(default=None, max_length=26)


class AnnouncementUpdate(BaseModel):
    """比赛公告更新（PUT /contests/{id}/announcement；空字符串 = 清空公告）。"""

    announcement: str = Field(default="", max_length=64 * 1024)


class ContestExtend(BaseModel):
    """赛时延时（POST /contests/{id}/extend）：新结束时间必须晚于当前结束时间。"""

    model_config = ConfigDict(extra="forbid")

    end_time: datetime


class ContestDelayStart(BaseModel):
    """赛前延迟开赛（POST /contests/{id}/delay-start）：整体后移分钟数，保持比赛时长。"""

    model_config = ConfigDict(extra="forbid")

    minutes: int = Field(ge=1, le=24 * 60)


class FreezeTimeUpdate(BaseModel):
    """调整封榜时间（PUT /contests/{id}/freeze-time；null = 取消封榜，仅未封榜时）。"""

    model_config = ConfigDict(extra="forbid")

    freeze_time: datetime | None = None


class ContestProblemItemOut(BaseModel):
    """比赛题目列表项（letter 为榜单元信息；详情另经统一入口端点获取）。

    solved 为本人在该比赛内的作答状态（仅详情 / 列表端点对登录用户填充）：
    true=本场已通过 / false=已尝试未通过 / null=未提交过（或匿名）。
    accepted_count / submission_count 为本场逐题统计（排除赛后补题）；
    封榜期对非管理角色按封榜边界截断，与榜单同口径。
    """

    model_config = ConfigDict(from_attributes=True)

    problem_id: uuid.UUID
    letter: str | None = None
    score: int
    sort_order: int
    title: str
    difficulty: int | None = None
    solved: bool | None = None
    accepted_count: int = 0
    submission_count: int = 0


class ContestSummary(BaseModel):
    """比赛列表项（中心 / 我的比赛 / 管理视图共用）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str | None = None
    logo: str | None = None
    contest_type: ContestType
    visibility: ContestVisibility = ContestVisibility.LISTED
    rule_type: RuleType
    start_time: datetime
    end_time: datetime
    register_start_time: datetime
    register_end_time: datetime
    # 封榜时间（绝对时刻；NULL = 不封榜）
    freeze_time: datetime | None = None
    board_frozen: bool
    status: ContestStatus
    problem_count: int = 0
    registered_count: int = 0
    created_at: datetime
    updated_at: datetime


class AdminContestRegistration(BaseModel):
    """正式比赛管理端名单：展示公开用户资料、当前比赛的参赛标识与原始报名时间。"""

    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    nickname: str
    avatar_url: str | None = None
    registered_at: datetime
    participant_identifier: str | None = None


class ContestDetail(ContestSummary):
    """比赛详情：报名状态与时间窗口能力位；题目仅在看题窗口内携带。"""

    identifier_prompt: str | None = None
    my_participant_identifier: str | None = None
    my_registration: RegistrationStatus | None = None
    can_register: bool = False
    can_view_problems: bool = False
    can_test: bool = False
    can_submit: bool = False
    can_manage: bool = False
    invite_link_active: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    submissions_scope: SubmissionScope
    server_now: datetime | None = None
    # 比赛公告（Markdown，赛时可改；主页 tab 公告条展示，空 = 未发布公告）
    announcement: str | None = None
    announcement_updated_at: datetime | None = None
    problems: list[ContestProblemItemOut] = Field(default_factory=list)


class ContestInviteLink(BaseModel):
    token: str


class ContestInviteRedeem(BaseModel):
    token: str = Field(min_length=1, max_length=128)


class ContestInviteDestination(BaseModel):
    contest_type: ContestType
    team_id: uuid.UUID | None = None


class BoardCell(BaseModel):
    """榜单单题格子（封榜快照照常展示封榜时刻前的成绩）。"""

    problem_id: uuid.UUID
    letter: str | None = None
    problem_score: int = 0
    accepted: bool = False
    attempts: int = 0
    penalty: int = 0
    score: int = 0
    is_frozen: bool = False
    accepted_at: datetime | None = None


class BoardRow(BaseModel):
    """榜单行（rank 由服务端按赛制排序后写入）。"""

    rank: int
    user_id: uuid.UUID
    nickname: str
    participant_identifier: str | None = None
    solved: int
    total_penalty: int
    total_score: int
    cells: list[BoardCell] = Field(default_factory=list)


class BoardOut(BaseModel):
    contest_id: uuid.UUID
    rule_type: RuleType
    board_frozen: bool
    rows: list[BoardRow] = Field(default_factory=list)
    # 当前登录用户自己的榜单行（封榜后与共享榜单同源快照；未报名 / 无提交为 None）。
    # 仅按 viewer 逐请求附加，绝不写入榜单缓存，避免串号泄漏。
    me: BoardRow | None = None


class ContestSubmissionItem(BaseModel):
    """比赛记录。赛前测试仅比赛管理者可见。"""

    contest_phase: str

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    problem_id: uuid.UUID
    letter: str | None = None
    problem_title: str | None = None
    language: str
    status: SubmissionStatus
    score: int | None = None
    time_used_ms: int | None = None
    memory_used_kb: int | None = None
    # 赛制快照（创建时落库，docs/contracts.md §9）：ACM 二值分不展示为 IOI 分数；
    # 历史数据可能为 NULL（快照列后补），可空
    rule_type: RuleType | None = None
    user_id: uuid.UUID
    nickname: str
    created_at: datetime


class MyContestItem(ContestSummary):
    """我的比赛项（我报名的比赛 + 报名状态；团队赛携带 team_id 供前端回团队上下文）。"""

    locked: bool = False
    my_registration: RegistrationStatus = RegistrationStatus.REGISTERED
    team_id: uuid.UUID | None = None


# ---- 滚榜（赛后大屏工具；数据只读，不改变榜单状态） ----


class RevealStep(BaseModel):
    """滚榜单步：揭晓一条封榜期提交（队伍行随之重排动画）。

    滚榜仅支持 ACM，`score` 在揭晓包里恒为 0（保留字段兼容既有客户端类型，
    不参与滚动语义）。
    """

    user_id: uuid.UUID
    nickname: str
    problem_id: uuid.UUID
    letter: str | None = None
    submission_id: uuid.UUID
    created_at: datetime
    accepted: bool
    score: int = 0
    # 该步后该格罚时（分钟，含历史罚时系数）
    penalty: int = 0
    # 该步后该格尝试次数（展示 WA 次数用）
    attempts: int = 0


class ScoreboardShowOut(BaseModel):
    """滚榜数据包：冻结快照榜（起点）+ 最终榜（终点）+ 揭晓序列（动画步骤）。

    **仅 ACM**：IOI 为部分分制，没有「过 / 没过」的翻盘叙事，端点直接拒绝（3002）。
    队伍揭晓顺序由服务端按「最终名次从差到好」生成，保证动画中
    每支队伍结算后不再移动（domjudge 式滚榜，docs/contracts.md §9）。
    """

    contest_id: uuid.UUID
    title: str
    rule_type: RuleType
    board_frozen: bool
    frozen_at: datetime | None = None
    problems: list[ContestProblemItemOut] = Field(default_factory=list)
    base_rows: list[BoardRow] = Field(default_factory=list)
    final_rows: list[BoardRow] = Field(default_factory=list)
    steps: list[RevealStep] = Field(default_factory=list)


class VirtualCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_time: AwareDatetime | None = None


class VirtualSummary(BaseModel):
    locked: bool = False
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    contest_id: uuid.UUID
    start_time: datetime
    end_time: datetime
    finished_at: datetime | None
    title: str
    team_id: uuid.UUID | None
    logo: str | None = None
    running: bool
    status: ContestStatus


class VirtualHistoryItem(VirtualSummary):
    # Current membership is room-specific; a locked history record reveals no count.
    registered_count: int | None


class AdminVirtualSummary(VirtualSummary):
    creator_id: uuid.UUID
    creator_nickname: str
    team_name: str | None
    rule_type: RuleType
    participant_count: int
    submission_count: int


class AdminVirtualParticipant(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user_id: uuid.UUID
    nickname: str
    joined_at: datetime


class AdminVirtualDetail(AdminVirtualSummary):
    participants: list[AdminVirtualParticipant]
    problems: list[ContestProblemItemOut]
    board: BoardOut


class VirtualPreview(BaseModel):
    active: uuid.UUID | None
    solved: int


class VirtualState(BaseModel):
    session: VirtualSummary
    detail: ContestDetail
    joined: bool
    now: datetime
    frozen: bool
    pending: bool = False
    board_mode: Literal["room", "history"]
    me: BoardRow | None = None
    rows: list[BoardRow] = Field(default_factory=list)
    records: list[ContestSubmissionItem] = Field(default_factory=list)
