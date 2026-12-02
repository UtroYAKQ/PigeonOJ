"""题库模型：题目、标签、验题、测试点、代码草稿。表结构对应 docs/contracts.md §7。

原位于 judge/models.py；按「每张表只有一个归属模块」原则迁入题库模块
。
提交 / 判题结果模型在 judge 模块。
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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.enums import CaseStatus, ProblemStatus, ProblemVisibility, TagStatus, VerificationStatus


class Problem(Base):
    """题目（docs/contracts.md §7）：team_id 非空为团队题目（teams 模块，0022 起落库）。"""

    __tablename__ = "problems"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    # 题目背景：必填题面要素；存量行由迁移 0014 回填「无」，server_default 兜底未显式传值的建题路径
    background: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'无'"))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    input_description: Mapped[str | None] = mapped_column(Text)
    output_description: Mapped[str | None] = mapped_column(Text)
    # 题面说明：可选题面要素，详情页渲染于题面最后（docs/contracts.md §7）
    note: Mapped[str | None] = mapped_column(Text)
    solution: Mapped[str | None] = mapped_column(Text)
    # 展示样例数组 [{"input", "output", "explanation"?}]，仅展示与自测，不参与判题
    # （≤10 组，input / output 各 ≤64KB，explanation 选填 ≤64KB，空 = 不展示解释）
    samples: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    samples_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # 测试点集合：生效集（判题唯一来源）/ 暂存集（NULL=无暂存改动）
    active_case_ids: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    pending_case_ids: Mapped[list | None] = mapped_column(JSONB)
    # SPJ 特判程序源码（MinIO 对象 key，C++17，docs/contracts.md §7.5）：
    # 生效集 / 暂存集双字段与测试点同语义；暂存 '' = 暂存移除特判程序
    spj_oss_id: Mapped[str | None] = mapped_column(String(512))
    pending_spj_oss_id: Mapped[str | None] = mapped_column(String(512))
    case_status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=CaseStatus.EMPTY)
    cases_revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # 暂存集已通过验题、待显式应用（验题与晋升解耦，见决策记录修订）
    pending_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    time_limit_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1000")
    memory_limit_mb: Mapped[int] = mapped_column(Integer, nullable=False, server_default="256")
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    # 难度分（手动填写，类似 Codeforces；NULL=未评分；仅约束非负，不设上限）
    difficulty: Mapped[int | None] = mapped_column(Integer)
    # 全站题目：private / public；组织题目（org_id 非空）：org_visible（题目二元化，无团队题）
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, server_default=ProblemVisibility.PUBLIC)
    # 归属组织；NULL=全站题目（组织题库，docs/contracts.md §5）
    org_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("organizations.id"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=ProblemStatus.DRAFT)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    # 验题通过时间即「已验题」事实载体（is_verified 列已移除，≡ verified_at 非空）
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_problems_owner", "owner_id"),
        Index("ix_problems_visibility_status", "visibility", "status"),
        Index("ix_problems_org_status", "org_id", "status"),
        CheckConstraint(
            "("
            "(org_id IS NULL AND visibility IN ('private','public')) OR"
            "(org_id IS NOT NULL AND visibility = 'org_visible')"
            ")",
            name="ck_problems_owner_visibility",
        ),
        CheckConstraint("(status <> 'published' OR verified_at IS NOT NULL)", name="ck_problems_published_verified"),
        CheckConstraint("difficulty IS NULL OR difficulty >= 0", name="ck_problems_difficulty_nonneg"),
    )

    @property
    def is_verified(self) -> bool:
        """已验题通过 ≡ verified_at 非空（列移除后的派生兼容字段，API 输出不变）。"""
        return self.verified_at is not None


class ProblemCounter(Base):
    """题目统计计数（docs/contracts.md §7 problem_counters）。

    与 problems 1:1；判题完成时以 upsert 原子累加，避免 problems 热行频繁 UPDATE。
    统计口径：排除 verify 提交与 pending/judging/system_error（见 docs/contracts.md §10）。
    """

    __tablename__ = "problem_counters"
    problem_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), primary_key=True
    )
    submission_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    accepted_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TeamProblemRef(Base):
    """团队题库引用（docs/contracts.md §6）：团队对全站 / 组织真实题的引用关系。

    题目二元化后，团队不再持有独立题目实体，仅以此关系把已有真实题纳入团队题库；
    团队口径统计见 TeamUserProblemStat，题目内容 / 测试点一律取源题。
    """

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
    """团队 × 成员 × 题 统计（团队限界上下文自持，docs/contracts.md §6）。

    仅累计 context_type=team 的提交；与题目本体统计（problem_counters）互不影响。
    """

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


class ProblemTag(Base):
    """标签定义（docs/contracts.md §7 problem_tags；admin 维护，归档不删除）。

    分类体系替代原 difficulty 三档枚举。
    """

    __tablename__ = "problem_tags"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    color: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=TagStatus.ACTIVE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ProblemTagRelation(Base):
    """题目-标签关联（docs/contracts.md §7 problem_tag_relations）。"""

    __tablename__ = "problem_tag_relations"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    problem_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("problems.id"), nullable=False)
    tag_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("problem_tags.id"), nullable=False)

    __table_args__ = (
        UniqueConstraint("problem_id", "tag_id", name="uq_problem_tag"),
        Index("ix_problem_tag_tag", "tag_id"),
    )


class ProblemVerification(Base):
    """验题记录（docs/contracts.md §7 problem_verifications）。"""

    __tablename__ = "problem_verifications"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    problem_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("problems.id"), nullable=False)
    # 指定验题人；链接邀请模式为空，验题通过时回写实际提交人
    verifier_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=VerificationStatus.PENDING)
    language: Mapped[str | None] = mapped_column(String(32))
    code: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (Index("ix_problem_verifications_problem_status", "problem_id", "status"),)


class TestCase(Base):
    """判题测试点（docs/contracts.md §7 test_cases）；行不可变版本化，
    集合成员资格由 problems.active_case_ids / pending_case_ids 定义；
    样例存 problems.samples，不落本表。"""

    __tablename__ = "test_cases"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    problem_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("problems.id"), nullable=False)
    name: Mapped[str | None] = mapped_column(String(64))
    input_oss_id: Mapped[str] = mapped_column(String(512), nullable=False)
    expected_output_oss_id: Mapped[str] = mapped_column(String(512), nullable=False)
    origin_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("test_cases.id"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    __table_args__ = (Index("ix_test_cases_problem_order", "problem_id", "sort_order"),)

class UserProblemBookmark(Base):
    """错题本收藏（docs/contracts.md §7 user_problem_bookmarks）：用户 × 题目 的收藏关系。

    手动收藏用于个人中心「错题本」聚合复习；一题一用户仅一条（唯一约束）；
    收藏不复制题目内容，详情 / 作答状态读取时回源。
    """

    __tablename__ = "user_problem_bookmarks"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    problem_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("problems.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    __table_args__ = (
        UniqueConstraint("user_id", "problem_id", name="uq_user_problem_bookmark"),
        Index("ix_user_problem_bookmark_user", "user_id", "created_at"),
        Index("ix_user_problem_bookmark_problem", "problem_id"),
    )
