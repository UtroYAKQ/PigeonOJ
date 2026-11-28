"""封榜快照：实时榜在封榜时刻的只读副本（docs/contracts.md §9.4）。

Revision ID: 0049
Revises: 0048
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contest_board_snapshots",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "contest_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contests.id"),
            nullable=False,
        ),
        sa.Column("frozen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rows", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index(
        "ix_contest_board_snapshots_contest_created",
        "contest_board_snapshots",
        ["contest_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_contest_board_snapshots_contest_created",
        table_name="contest_board_snapshots",
    )
    op.drop_table("contest_board_snapshots")