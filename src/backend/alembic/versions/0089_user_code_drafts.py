"""Cloud drafts, separate from submission history. No legacy browser data imported."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0089_user_code_drafts"
down_revision = "0088_storage_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_code_drafts",
        sa.Column("user_id", UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("problem_id", UUID(), sa.ForeignKey("problems.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("language", sa.String(16), primary_key=True),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
        sa.CheckConstraint("octet_length(code) <= 65536", name="ck_user_code_drafts_size"),
        sa.CheckConstraint(
            "language IN ('cpp17','python3.12','java21','php8.3','sqlite')",
            name="ck_user_code_drafts_language",
        ),
    )


def downgrade() -> None:
    op.drop_table("user_code_drafts")
