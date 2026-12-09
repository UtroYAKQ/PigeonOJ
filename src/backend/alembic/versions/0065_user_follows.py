"""社交关注：新增 user_follows（用户 × 用户 关注关系）。

关注是纯关系信号，不参与权限判定（docs/contracts.md §4.2）：
- (follower_id, followee_id) 唯一，重复关注幂等；
- CHECK 禁止自关注；
- 两个方向索引分别服务「我的关注 / 我的粉丝」按时间倒序分页与计数；
- 增加 users.nickname 的 trigram 索引，服务昵称模糊用户搜索（pg_trgm 已在 0059 安装）。

Revision ID: 0065
Revises: 0064
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0065"
down_revision = "0064"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_follows",
        sa.Column(
            "follower_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "followee_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("follower_id <> followee_id", name="ck_user_follows_not_self"),
    )
    op.create_index(
        "ix_user_follows_follower_created",
        "user_follows",
        ["follower_id", "created_at"],
    )
    op.create_index(
        "ix_user_follows_followee_created",
        "user_follows",
        ["followee_id", "created_at"],
    )
    op.create_index(
        "ix_users_nickname_trgm",
        "users",
        ["nickname"],
        postgresql_using="gin",
        postgresql_ops={"nickname": "gin_trgm_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_users_nickname_trgm", table_name="users")
    op.drop_index("ix_user_follows_followee_created", table_name="user_follows")
    op.drop_index("ix_user_follows_follower_created", table_name="user_follows")
    op.drop_table("user_follows")
