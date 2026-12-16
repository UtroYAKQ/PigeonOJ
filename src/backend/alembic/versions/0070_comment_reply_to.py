"""Add comments.reply_to_id for naming the replied-to reply within two-level comments.

Revision ID: 0070
Revises: 0069
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "comments",
        sa.Column(
            "reply_to_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("comments.id"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("comments", "reply_to_id")
