"""团队模块数据模型：teams / team_members / team_member_applications。

表结构与 docs/contracts.md §6 对齐；团队角色经 user_roles（scope='team'、
object_id=team_id）授权，本模块不含独立角色表。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.enums import TeamApplicationStatus, TeamMemberStatus, TeamStatus, TeamVisibility


class Team(Base):
    """团队（docs/contracts.md §6）。解散为软解散，成员资源默认归档不物理删除。"""

    __tablename__ = "teams"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    avatar_url: Mapped[str | None] = mapped_column(String(512))
    creator_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=TeamStatus.ACTIVE, server_default=TeamStatus.ACTIVE
    )
    # 可见性：public 团队中心可见可直接申请加入；private 不进团队中心（仅邀请链接申请）
    visibility: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=TeamVisibility.PRIVATE,
        server_default=TeamVisibility.PRIVATE,
    )
    # 归属组织：新建团队必填（经组织端点创建）；存量可空，由 admin 指派后方可引用组织题库题目
    org_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"))
    disbanded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        Index("ix_teams_creator", "creator_id"),
        Index("ix_teams_status", "status"),
        Index("ix_teams_visibility_status", "visibility", "status"),
        Index("ix_teams_org", "org_id"),
    )


class TeamMember(Base):
    """团队成员（仅记录成员身份与入 / 退队状态；角色在 user_roles 中按 scope='team' 查询）。"""

    __tablename__ = "team_members"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=TeamMemberStatus.ACTIVE,
        server_default=TeamMemberStatus.ACTIVE,
    )
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 成员备注：本人可备注自己，团队创建者 / 管理员可备注任意成员；展示于昵称之后
    note: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        Index(
            "uq_team_members_active",
            "team_id",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_team_members_user", "user_id"),
    )


class TeamMemberApplication(Base):
    """团队加入申请（pending 唯一约束防止同一人重复申请同一团队）。"""

    __tablename__ = "team_member_applications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    # 使用的邀请链接令牌（数据存 Redis，仅记录使用来源）
    invite_token: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default=TeamApplicationStatus.PENDING,
        server_default=TeamApplicationStatus.PENDING,
    )
    applied_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index(
            "uq_team_applications_pending",
            "team_id",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_team_applications_user_status", "user_id", "status"),
    )

class TeamProblemRef(Base):
    """团队题库引用（docs/contracts.md §6）：团队对全站 / 组织真实题的引用关系。"""

    __tablename__ = "team_problem_refs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False
    )
    problem_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), nullable=False
    )
    referenced_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    referenced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("team_id", "problem_id", name="uq_team_problem_ref"),
        Index("ix_team_problem_ref_team", "team_id"),
        Index("ix_team_problem_ref_problem", "problem_id"),
    )


class TeamUserProblemStat(Base):
    """团队 × 成员 × 题 统计（团队限界上下文自持，docs/contracts.md §6）。"""

    __tablename__ = "team_user_problem_stats"
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True
    )
    problem_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    submission_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    accepted_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    first_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (Index("ix_team_user_problem_stat_team", "team_id"),)


class Homework(Base):
    __tablename__ = "homeworks"
    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, default=uuid.uuid4)
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id"))
    creator_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    set_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("problem_sets.id"))
    title: Mapped[str] = mapped_column(String(128))
    instructions: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    show_editorial: Mapped[bool] = mapped_column(Boolean)
    allow_late: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        Index("ix_homeworks_team_created", "team_id", "created_at"),
        CheckConstraint("starts_at < due_at", name="ck_homework_window"),
    )


class HomeworkProblem(Base):
    __tablename__ = "homework_problems"
    homework_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("homeworks.id"), primary_key=True)
    problem_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("problems.id"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer)


class HomeworkMember(Base):
    __tablename__ = "homework_members"
    homework_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("homeworks.id"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    feedback: Mapped[str | None] = mapped_column(Text)
