"""编辑器主题：移除 tokyo-night 并回退到 default（docs/contracts.md §4）。

Revision ID: 0052
Revises: 0051
"""
from __future__ import annotations

from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE users SET editor_theme = 'default' WHERE editor_theme = 'tokyo-night'")


def downgrade() -> None:
    pass