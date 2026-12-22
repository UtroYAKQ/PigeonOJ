"""比赛模型：contests / contest_problems / contest_registrations / contest_rankings。

表结构对应 docs/contracts.md §9。团队比赛（team_id 非空）随 teams 模块开放：
列与 CHECK 约束先按契约落齐，teams 表建立后由其迁移补 FK 约束。
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.enums import ContestStatus, ContestType, ContestVisibility, RegistrationStatus


class Contest(Base):
    """比赛（公开 / 团队；计分按 rule_type 区分 ACM / IOI）。"""

    __tablename__ = "contests"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # 比赛头像（Markdown 图片 URL 语义，经 /files/upload/image 上传；前端卡片 / 详情横幅展示）
    logo: Mapped[str | None] = mapped_column(String(512))
    # NULL: not collected; empty string: enabled with no extra instructions.
    identifier_prompt: Mapped[str | None] = mapped_column(String(256))
    contest_type: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=ContestType.PUBLIC
    )
    visibility: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ContestVisibility.LISTED, server_default=ContestVisibility.LISTED,
    )
    invite_token_hash: Mapped[str | None] = mapped_column(String(64))
    # 团队比赛所属团队；FK → teams.id 随 teams 模块迁移补齐
    team_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    rule_type: Mapped[str] = mapped_column(String(8), nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    register_start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    register_end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # 封榜时间（绝对时刻；NULL = 不封榜；须晚于 start_time 且不晚于 end_time）
    freeze_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    board_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # 进入封榜时刻（滚榜揭晓序列的数据源边界：封榜期提交 = created_at >= frozen_at）
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 比赛公告（Markdown，赛时可改；详情页主页 tab 公告条展示）
    announcement: Mapped[str | None] = mapped_column(Text)
    announcement_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=ContestStatus.SCHEDULED
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("register_end_time <= end_time", name="ck_contests_register_end"),
        CheckConstraint("start_time < end_time", name="ck_contests_time_range"),
        CheckConstraint(
            "freeze_time IS NULL OR (freeze_time > start_time AND freeze_time <= end_time)",
            name="ck_contests_freeze_time",
        ),
        CheckConstraint("contest_type IN ('public','team')", name="ck_contests_type"),
        CheckConstraint("visibility IN ('listed','unlisted')", name="ck_contests_visibility"),
        CheckConstraint("rule_type IN ('ACM','IOI')", name="ck_contests_rule"),
        Index("ix_contests_status_start", "status", "start_time"),
        Index("ix_contests_team_type", "team_id", "contest_type"),
    )


class ContestProblem(Base):
    """比赛题目关联（letter 自动分配 A/B/C…；score 为 IOI 单题分值）。"""

    __tablename__ = "contest_problems"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contest_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contests.id"), nullable=False
    )
    problem_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("problems.id"), nullable=False)
    letter: Mapped[str | None] = mapped_column(String(4))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    score: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("contest_id", "problem_id", name="uq_contest_problems_contest_problem"),
        Index("ix_contest_problems_problem", "problem_id"),
    )


class ContestRegistration(Base):
    """比赛报名（唯一约束防重复；cancelled 保留记录）。"""

    __tablename__ = "contest_registrations"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contest_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contests.id"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    participant_identifier: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=RegistrationStatus.REGISTERED
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("contest_id", "user_id", name="uq_contest_registrations_contest_user"),
        Index("ix_contest_registrations_user", "user_id"),
    )


class ContestInviteGrant(Base):
    """已登录的用户兑换的邀请，仅在当前链接代次有效。"""

    __tablename__ = "contest_invite_grants"
    contest_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contests.id", ondelete="CASCADE"), primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class ContestRanking(Base):
    """比赛实时榜行：(contest, user, problem) 唯一；is_frozen 为历史兼容标记。

    榜单始终随判题更新（含封榜期提交）；封榜另存只读快照（contest_board_snapshots），
    普通用户封榜期读快照，管理真实榜 / 解冻后读本表。更新带 WHERE is_frozen = false
    的条件写入（docs/contracts.md §9.4）。
    """

    __tablename__ = "contest_rankings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contest_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contests.id"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    problem_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("problems.id"), nullable=False)
    accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    penalty: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    score: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("contest_id", "user_id", "problem_id", name="uq_contest_rankings_row"),
        Index("ix_contest_rankings_contest_frozen", "contest_id", "is_frozen"),
    )

class ContestBoardSnapshot(Base):
    """封榜快照：实时榜在封榜时刻的只读副本（rows = BoardOut.rows 的 JSON）。

    实时榜（contest_rankings）在封榜后继续更新；普通用户封榜期读本快照，
    管理真实榜 / 解冻后读实时榜。昵称属于展示字段，不写入快照，读时按当前资料补齐。
    """

    __tablename__ = "contest_board_snapshots"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    contest_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("contests.id"), nullable=False
    )
    frozen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    rows: Mapped[list] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_contest_board_snapshots_contest_created", "contest_id", "created_at"),
    )


class VirtualSession(Base):
    __tablename__ = "contest_virtual_sessions"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    contest_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contests.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    penalty_factor: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        Index("ix_virtual_user_start", "user_id", "start_time"),
        CheckConstraint("start_time < end_time", name="ck_virtual_window"),
    )


class VirtualParticipant(Base):
    """The session creator is also a participant. Joining never grants original contest access."""

    __tablename__ = "contest_virtual_participants"
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("contest_virtual_sessions.id"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (Index("ix_virtual_participant_user", "user_id", "session_id"),)
