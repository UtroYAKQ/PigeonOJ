"""编辑器主题套件化：明暗配对合并为单一主题值（docs/contracts.md §4）。

Revision ID: 0053
Revises: 0052
"""
from __future__ import annotations

from alembic import op

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE users
        SET editor_theme = CASE
            WHEN editor_theme IN ('github-light', 'github-dark') THEN 'github'
            WHEN editor_theme = 'vscode-dark' THEN 'vscode'
            WHEN editor_theme = 'material-dark' THEN 'material'
            WHEN editor_theme = 'nord' THEN 'default'
            WHEN editor_theme = 'dracula' THEN 'default'
            ELSE editor_theme
        END
        """
    )


def downgrade() -> None:
    pass