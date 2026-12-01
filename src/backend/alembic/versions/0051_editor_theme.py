"""用户偏好：编辑器主题（docs/contracts.md §4）。

Revision ID: 0051
Revises: 0050
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("editor_theme", sa.String(32), nullable=False, server_default="default"),
    )


def downgrade() -> None:
    op.drop_column("users", "editor_theme")