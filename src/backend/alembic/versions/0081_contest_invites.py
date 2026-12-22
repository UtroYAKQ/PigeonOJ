"""Add independent contest visibility and revocable link grants."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0081_contest_invites"
down_revision = "0080_contest_identifier"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "contests", sa.Column("visibility", sa.String(16), nullable=False, server_default="listed"),
    )
    op.create_check_constraint(
        "ck_contests_visibility", "contests", "visibility IN ('listed','unlisted')",
    )
    op.add_column("contests", sa.Column("invite_token_hash", sa.String(64), nullable=True))
    op.create_table(
        "contest_invite_grants",
        sa.Column(
            "contest_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("contests.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column(
            "user_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column("token_hash", sa.String(64), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("contest_invite_grants")
    op.drop_column("contests", "invite_token_hash")
    op.drop_constraint("ck_contests_visibility", "contests", type_="check")
    op.drop_column("contests", "visibility")
