"""判题模块模型：沙箱配置、提交与逐测试点结果。

表结构对应 docs/contracts.md §10；题目 / 测试点表在 problems 模块
。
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
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.enums import SubmissionContextType, SubmissionStatus, SubmitType


class SandboxConfig(Base):
    """沙箱语言级配置（docs/contracts.md §10 sandbox_configs）。

    题目限制为系统基准，所有语言按本表比例换算有效限制（2026-08-15-language-limit-ratio）。
    """

    __tablename__ = "sandbox_configs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    language: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    cpu_limit: Mapped[int | None] = mapped_column(Integer)
    time_ratio: Mapped[float] = mapped_column(nullable=False, server_default="1.0")
    memory_ratio: Mapped[float] = mapped_column(nullable=False, server_default="1.0")
    memory_min_mb: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    process_limit: Mapped[int | None] = mapped_column(Integer)
    filesystem_readonly: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    output_limit_kb: Mapped[int | None] = mapped_column(Integer)
    disk_quota_mb: Mapped[int | None] = mapped_column(Integer)
    cpu_cores: Mapped[int | None] = mapped_column(Integer)
    network_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Submission(Base):
    """提交（练习 / 验题；比赛上下文随 contests 模块扩展）。"""

    __tablename__ = "submissions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    problem_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("problems.id"), nullable=False)
    # 新提交快照；迁移时一次性补当前可证题名，无法安全恢复则为 NULL。
    problem_title_snapshot: Mapped[str | None] = mapped_column(String(255))
    contest_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # contests 模块上线后补 FK
    verification_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("problem_verifications.id"))
    language: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    submit_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default=SubmitType.PRACTICE)
    # 赛制快照：比赛提交创建时从所属比赛快照；练习 / 验题为 NULL（按 IOI 部分计分）
    rule_type: Mapped[str | None] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(24), nullable=False, server_default=SubmissionStatus.PENDING)
    # 当前派发令牌（uuid4 hex）：send_job 生成并随 SubmitJob 下发；结果落库按此做条件更新，
    # 重新派发会覆盖，旧执行者的迟到结果因令牌不匹配被拒（docs/contracts.md §10.11）
    sqlite_revision: Mapped[int | None] = mapped_column(Integer)
    dispatch_token: Mapped[str | None] = mapped_column(String(64))
    score: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    time_used_ms: Mapped[int | None] = mapped_column(Integer)
    memory_used_kb: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    virtual_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contest_virtual_sessions.id"), index=True
    )
    homework_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("homeworks.id"))
    is_late: Mapped[bool] = mapped_column(Boolean, server_default="false")
    contest_phase: Mapped[str | None] = mapped_column(
        String(8), default=lambda ctx: "official" if ctx.get_current_parameters().get("submit_type") == "contest" else None
    )
    # 提交来源上下文（与 submit_type 正交，docs/contracts.md §10）：
    # global=全站入口 / org=组织题库入口 / team=团队空间或团队赛入口
    context_type: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=SubmissionContextType.GLOBAL
    )
    context_org_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id")
    )
    context_team_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    __table_args__ = (
        Index("ix_submissions_homework_user", "homework_id", "user_id"),
        CheckConstraint("""(submit_type = 'homework' AND homework_id IS NOT NULL AND context_type = 'team'
AND contest_id IS NULL AND verification_id IS NULL) OR
(submit_type <> 'homework' AND homework_id IS NULL AND NOT is_late)""", name="ck_submission_homework"),
        CheckConstraint("(virtual_session_id IS NULL AND ((submit_type = 'contest' AND contest_phase IS NOT NULL AND contest_phase IN ('pre','official','post')) OR (submit_type <> 'contest' AND contest_phase IS NULL))) OR (virtual_session_id IS NOT NULL AND contest_id IS NOT NULL AND submit_type = 'contest' AND contest_phase IS NOT NULL AND contest_phase = 'virtual')", name="ck_submission_phase"),
        Index("ix_submissions_user_problem_created", "user_id", "problem_id", "created_at"),
        Index("ix_submissions_problem_created", "problem_id", "created_at"),
        Index("ix_submissions_contest_created", "contest_id", "created_at"),
        # 管理端全站提交列表：按来源 / 提交类型过滤后按时间倒序分页
        Index("ix_submissions_context_created", "context_type", "created_at"),
        Index("ix_submissions_submit_type_created", "submit_type", "created_at"),
        Index("ix_submissions_status", "status"),
        # 维护巡检按 status + updated_at 过滤排序；用户提交列表按 user + created_at 分页
        Index("ix_submissions_status_updated", "status", "updated_at"),
        Index("ix_submissions_user_created", "user_id", "created_at"),
        Index("ix_submissions_verification", "verification_id"),
        Index("ix_submissions_context_org", "context_type", "context_org_id"),
        Index("ix_submissions_context_team", "context_type", "context_team_id"),
        CheckConstraint(
            "(submit_type <> 'verify' OR verification_id IS NOT NULL)",
            name="ck_submissions_verify_has_verification",
        ),
        CheckConstraint(
            "(context_type = 'personal' AND submit_type = 'practice' AND context_team_id IS NULL AND context_org_id IS NULL AND contest_id IS NULL AND homework_id IS NULL AND verification_id IS NULL) OR "
            "(context_type = 'global' AND context_org_id IS NULL AND context_team_id IS NULL) OR "
            "(context_type = 'org' AND context_org_id IS NOT NULL AND context_team_id IS NULL) OR "
            "(context_type = 'team' AND context_team_id IS NOT NULL)",
            name="ck_submissions_context",
        ),
    )


class SubmissionTestCaseResult(Base):
    """逐测试点判题结果（期望输出与运行输出不返回前端）。"""

    __tablename__ = "submission_test_case_results"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    submission_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("submissions.id"), nullable=False)
    test_case_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("test_cases.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    time_used_ms: Mapped[int | None] = mapped_column(Integer)
    memory_used_kb: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    output: Mapped[str | None] = mapped_column(Text)
    # SPJ 判定信息（特判程序 stdout ≤2KB；非 SPJ 提交为 NULL，docs/contracts.md §10.6）
    message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    __table_args__ = (UniqueConstraint("submission_id", "test_case_id", name="uq_submission_case"), Index("ix_results_test_case", "test_case_id"))
