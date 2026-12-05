"""题单模型：problem_sets / problem_set_items。表结构对应 docs/contracts.md §8。

团队题单（team_id 非空）由团队空间创建，恒 team_visible，仅团队端点可见。
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.enums import ProblemSetStatus, ProblemSetVisibility


class ProblemSet(Base):
    """题单（docs/contracts.md §8）。"""

    __tablename__ = "problem_sets"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    # 归属团队；NULL=非团队题单。FK → teams.id 随 teams 模块迁移补齐
    team_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # 归属组织；NULL=非组织题单（组织预设题单为组织成员共享模板）
    org_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id")
    )
    # 团队题单导入来源（复制快照溯源；仅团队题单可非空）
    source_org_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id")
    )
    source_set_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("problem_sets.id")
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    visibility: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=ProblemSetVisibility.PUBLIC
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=ProblemSetStatus.ACTIVE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        # 归属与可见性匹配：全站 public/private；团队恒 team_visible；组织恒 org_visible
        CheckConstraint(
            "("
            "(team_id IS NULL     AND org_id IS NULL     AND visibility IN ('public','private')) OR"
            "(team_id IS NOT NULL AND org_id IS NULL     AND visibility = 'team_visible') OR"
            "(team_id IS NULL     AND org_id IS NOT NULL AND visibility = 'org_visible')"
            ")",
            name="ck_problem_sets_owner_visibility",
        ),
        # 导入来源只属于团队题单
        CheckConstraint(
            "source_org_id IS NULL OR team_id IS NOT NULL",
            name="ck_problem_sets_source_scope",
        ),
        Index("ix_problem_sets_owner_status", "owner_id", "status"),
        Index("ix_problem_sets_team_visibility", "team_id", "visibility"),
        Index("ix_problem_sets_org_status", "org_id", "status"),
        Index("ix_problem_sets_source_org", "source_org_id"),
        # 同一团队同一来源题单只允许导入一次（并发兜底）
        Index(
            "uq_problem_sets_team_source",
            "team_id",
            "source_set_id",
            unique=True,
            postgresql_where=text("source_set_id IS NOT NULL"),
        ),
    )


class ProblemSetItem(Base):
    """题单题目关联（按 sort_order 编排；题单内 UNIQUE 防重复加入）。"""

    __tablename__ = "problem_set_items"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    problem_set_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("problem_sets.id"), nullable=False
    )
    problem_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("problems.id"), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    added_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("problem_set_id", "problem_id", name="uq_problem_set_items_set_problem"),
        Index("ix_problem_set_items_problem", "problem_id"),
    )
