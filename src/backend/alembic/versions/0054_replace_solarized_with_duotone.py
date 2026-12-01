"""编辑器主题：移除 solarized 并回退到 default（docs/contracts.md §4）。

Revision ID: 0054
Revises: 0053
"""
from __future__ import annotations

from alembic import op

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE users SET editor_theme = 'default' WHERE editor_theme = 'solarized'")


def downgrade() -> None:
    pass