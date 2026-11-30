"""提交派发令牌：防止旧执行者迟到结果覆盖当前派发

Revision ID: 0050
Revises: 0049
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("submissions", sa.Column("dispatch_token", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("submissions", "dispatch_token")