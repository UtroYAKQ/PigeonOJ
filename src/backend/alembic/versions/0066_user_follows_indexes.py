"""补齐 user_follows 关注方向索引（兼容既有 0065 表结构）。

Revision ID: 0066
Revises: 0065

已有环境的 user_follows 以 (follower_id, followee_id) 为复合主键，
但可能只有 followee 方向索引；本迁移补 follower 方向索引（存在则跳过），
保证「我的关注」按用户 + 关注时间倒序分页有索引可用。
"""
from __future__ import annotations

from alembic import op

revision = "0066"
down_revision = "0065"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_user_follows_follower_created "
        "ON user_follows (follower_id, created_at)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_users_nickname_trgm "
        "ON users USING gin (nickname gin_trgm_ops)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_user_follows_follower_created")
