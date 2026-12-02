"""错题本：新增 user_problem_bookmarks（用户 × 题目 收藏关系）。

手动收藏用于个人中心「错题本」聚合复习；一题一用户仅一条（唯一约束），
收藏不复制题目内容，详情 / 作答状态读取时回源。

Revision ID: 0058
Revises: 0057
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_problem_bookmarks",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "problem_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("problems.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("user_id", "problem_id", name="uq_user_problem_bookmark"),
    )
    op.create_index(
        "ix_user_problem_bookmark_user",
        "user_problem_bookmarks",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_user_problem_bookmark_problem",
        "user_problem_bookmarks",
        ["problem_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_user_problem_bookmark_problem", table_name="user_problem_bookmarks")
    op.drop_index("ix_user_problem_bookmark_user", table_name="user_problem_bookmarks")
    op.drop_table("user_problem_bookmarks")