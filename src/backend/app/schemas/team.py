"""团队模块请求 / 响应模型（docs/contracts.md §6）。"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.enums import (
    TeamApplicationStatus,
    TeamMemberStatus,
    TeamStatus,
    TeamVisibility,
)
from app.schemas.contest import ContestCreate
from app.schemas.problem import TeamProblemSummary
from app.utils.validation import validate_nickname


@dataclass(frozen=True)
class TeamMemberBrief:
    """在册成员最小信息（团队题单排行榜 / 提交记录按成员口径过滤用）。"""

    user_id: uuid.UUID
    nickname: str
    avatar_url: str | None


class TeamCreate(BaseModel):
    """创建团队（组织上下文：org_admin，经 POST /orgs/{org_id}/teams；创建者自动
    team_creator 并写入成员记录，orgs.md）。

    visibility：public 团队中心可见可直接申请加入；private 仅经邀请链接申请（默认）。
    """

    name: str = Field(min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=2000)
    avatar_url: str | None = Field(default=None, max_length=512)
    visibility: TeamVisibility = TeamVisibility.PRIVATE

    @field_validator("name")
    @classmethod
    def name_valid(cls, value: str) -> str:
        # 复用昵称规则：1-64 可见字符、去首尾空白
        validate_nickname(value)
        return value.strip()


class TeamUpdate(BaseModel):
    """编辑团队信息（缺省不动；avatar_url 由前端经图片上传获得外链后传入）。"""

    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=2000)
    avatar_url: str | None = Field(default=None, max_length=512)
    visibility: TeamVisibility | None = None

    @field_validator("name")
    @classmethod
    def name_valid(cls, value: str | None) -> str | None:
        if value is not None:
            validate_nickname(value)
        return value.strip() if value is not None else None


class TeamSummary(BaseModel):
    """团队列表项 / 摘要。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    avatar_url: str | None
    created_at: datetime
    member_count: int = 0
    pending_application_count: int = 0

    # 可见性：public 团队中心可见；private 仅邀请链接申请
    visibility: TeamVisibility = TeamVisibility.PRIVATE
    # 当前用户在该团队的角色：creator / admin / member；非成员视图为 None
    my_role: str | None = None


class TeamDetail(TeamSummary):
    """团队详情（成员可见；含创建人、状态与归属组织）。"""

    creator_id: uuid.UUID
    status: TeamStatus
    disbanded_at: datetime | None
    # 归属组织（组织题单导入来源判定 / 前端标注）
    org_id: uuid.UUID | None = None
    org_name: str | None = None


class TeamAdminSummary(TeamSummary):
    """团队管理列表项（admin 视图，docs/contracts.md §6.5）：
    带团队状态与创建人昵称；my_role 恒为 None（管理视图不代表成员身份）。"""

    status: TeamStatus
    creator_id: uuid.UUID
    creator_nickname: str | None = None
    # 团队空间资源计数（题库非归档 / 题单未下线 / 比赛与作业全部状态）
    problem_count: int = 0
    problem_set_count: int = 0
    contest_count: int = 0
    homework_count: int = 0


class TeamAdminDetail(TeamDetail):
    """团队管理详情（admin 视图，免团队成员校验）：在成员详情上追加创建人昵称
    与团队空间资源计数（题库 / 题单 / 比赛 / 作业，全部状态）。"""

    creator_nickname: str | None = None
    problem_count: int = 0
    problem_set_count: int = 0
    contest_count: int = 0
    homework_count: int = 0


class TeamMemberOut(BaseModel):
    """成员列表项。"""

    user_id: uuid.UUID
    nickname: str
    avatar_url: str | None
    status: TeamMemberStatus
    joined_at: datetime
    is_creator: bool = False
    is_admin: bool = False
    # 成员备注：本人 / 团队管理可设置；展示于昵称之后
    note: str | None = None


class TeamMemberNote(BaseModel):
    """设置成员备注（本人可备注自己；团队创建者 / 管理员可备注任意成员；空串 = 清除）。"""

    note: str | None = Field(default=None, max_length=64)


class TeamApplicationOut(BaseModel):
    """加入申请列表项。"""

    id: uuid.UUID
    team_id: uuid.UUID
    user_id: uuid.UUID
    nickname: str
    invite_token: str | None
    status: TeamApplicationStatus
    applied_at: datetime
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None


class TeamInviteCreated(BaseModel):
    """邀请链接创建响应（token 存 Redis，链接不可撤销、可多人使用）。"""

    token: str
    expires_at: datetime


class TeamInviteResolved(BaseModel):
    """邀请链接解析响应（public：落地页展示团队与有效期）。"""

    team_id: uuid.UUID
    team_name: str
    avatar_url: str | None = None
    expires_at: datetime


class TeamApplicationSubmit(BaseModel):
    """提交加入申请（invite_token 可选：经邀请链接提交时记录来源）。"""

    invite_token: str | None = Field(default=None, max_length=64)


class TeamApplicationReview(BaseModel):
    """审批加入申请（approve=true 通过并授权 team_member；false 拒绝）。"""

    approve: bool


class TeamAdminFlag(BaseModel):
    """分配 / 取消团队管理员（仅创建者）。"""

    is_admin: bool


# ==================== 团队空间（题库 / 题单 / 比赛，docs/contracts.md §6.4） ====================


class TeamProblemReferenceCreate(BaseModel):
    """引用题目进入团队题库（team_creator / team_admin）。

    来源池 = 本组织组织题库（org_id = 团队归属组织）∪ 全站公开题，已发布；
    引用后归属该团队、可见性切换为团队分支（单向，不设移出通道）。
    """

    problem_id: uuid.UUID



class TeamProblemReferenceBatch(BaseModel):
    """批量引用进团队题库（一次 1~50 题）：可见性对整批统一生效。"""

    problem_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)



class TeamProblemReferenceFailure(BaseModel):
    """批量引用中单题失败项（已成功项照常落库）。"""

    problem_id: uuid.UUID
    code: int
    message: str


class TeamProblemReferenceBatchResult(BaseModel):
    """批量引用结果：部分成功语义（成功项 + 失败项逐题返回）。"""

    referenced: list[TeamProblemSummary] = Field(default_factory=list)
    failed: list[TeamProblemReferenceFailure] = Field(default_factory=list)


class TeamProblemSetCreate(BaseModel):
    """创建团队题单（team_creator / team_admin；team_id 由路径给定）。

    团队题单恒 team_visible（全队成员可见）；原复制本人全站题单机制
    随个人出题取消一并移除（组织化改造：全站题单仅 admin 可建）。
    """

    title: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)


class TeamProblemSetImport(BaseModel):
    """从组织预设题单一键导入团队题单（团队管理者 + 来源组织管理员）。

    目标团队必须归属来源组织（跨组织不互通）；同一团队同一来源题单只允许导入一次。
    """

    model_config = ConfigDict(extra="forbid")

    org_id: uuid.UUID
    set_id: uuid.UUID


class TeamContestCreate(ContestCreate):
    """创建团队比赛（team_creator / team_admin；contest_type='team'、team_id 由路径给定）。

    编排候选为已发布的全站公开题和本团队已引用题。
    """

    pass
