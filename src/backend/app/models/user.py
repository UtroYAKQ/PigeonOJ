"""用户模块数据模型：users / user_sessions / user_follows / roles / user_roles。

表结构与 docs/contracts.md §4、docs/architecture.md §5 权限设计对齐；
唯一来源是 alembic/versions/ 下的迁移 SQL。

"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Integer,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.enums import EditorFontFamily, EditorTheme, UserStatus, Theme, UserRoleScope


class User(Base):
    """用户账号（docs/contracts.md §4）。"""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    password: Mapped[str] = mapped_column(String(255), nullable=False)  # bcrypt 哈希
    nickname: Mapped[str] = mapped_column(String(64), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String(512))
    signature: Mapped[str | None] = mapped_column(String(255))
    affiliation: Mapped[str | None] = mapped_column(String(80))
    theme: Mapped[str] = mapped_column(String(32), nullable=False, default=Theme.LIGHT)
    # 编辑器偏好（docs/contracts.md §4；前端 Monaco 字号 / 字体消费）
    editor_font_size: Mapped[int] = mapped_column(Integer, nullable=False, default=14)
    editor_font_family: Mapped[str] = mapped_column(
        String(32), nullable=False, default=EditorFontFamily.JETBRAINS_MONO
    )
    editor_theme: Mapped[str] = mapped_column(String(32), nullable=False, default=EditorTheme.DEFAULT)
    # active / frozen / banned / deleted（语义见 docs/contracts.md §4.3）
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=UserStatus.ACTIVE, server_default=UserStatus.ACTIVE)
    # 冻结到期时刻：非空 = 短时冻结（登录失败超次自动置入），到期自动恢复 active；
    # 空 = 人工冻结（无限期，仅人工解冻）
    frozen_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=lambda: datetime.now(timezone.utc)
    )

    __table_args__ = (Index("ix_users_status", "status"),)


class UserSession(Base):
    """登录会话（docs/contracts.md §4 user_sessions；token 存 SHA-256 哈希）。"""

    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)  # sha256 hex
    device_info: Mapped[str | None] = mapped_column(String(255))
    ip_address: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)
    # 离线解析（ip2region xdb）：登录地「中国 北京 北京市 移动」；内网记「内网IP」；NULL=解析失败
    location: Mapped[str | None] = mapped_column(String(128))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_user_sessions_user_expires_revoked", "user_id", "expires_at", "revoked_at"),
        # 在线用户面板按 last_active_at 窗口过滤；未撤销会话才是候选
        Index(
            "ix_user_sessions_last_active",
            "last_active_at",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )


class UserFollow(Base):
    """用户关注关系（docs/contracts.md §4.2）。

    - 复合主键 (follower, followee) = 一行关注边；重复关注幂等；
    - 禁止自关注（CHECK）；账号软注销时关系保留，查询按账号状态过滤；
    - 关注是纯关系信号：不参与任何权限判定，不产生通知 / 动态流。
    """

    __tablename__ = "user_follows"

    follower_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    followee_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("follower_id <> followee_id", name="ck_user_follows_not_self"),
        Index("ix_user_follows_follower_created", "follower_id", "created_at"),
        Index("ix_user_follows_followee_created", "followee_id", "created_at"),
    )


class Role(Base):
    """角色定义（静态种子：admin / user / team_creator / team_admin / team_member；tutor 已下线）。"""

    __tablename__ = "roles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class UserRole(Base):
    """运行时角色授权（docs/architecture.md）：scope='global' 时 object_id 为 NULL。"""

    __tablename__ = "user_roles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("roles.id"), nullable=False)
    # global / team（team 场景 object_id = 团队 id；全局角色 object_id = NULL）
    scope: Mapped[str] = mapped_column(String(8), nullable=False, default=UserRoleScope.GLOBAL)
    object_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "role_id", "scope", "object_id", name="uq_user_roles_user_role_scope_object"),
    )

