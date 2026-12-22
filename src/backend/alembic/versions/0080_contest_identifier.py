"""Optional per-contest participant identifiers; existing contests remain unchanged."""
import sqlalchemy as sa
from alembic import op

revision = "0080_contest_identifier"
down_revision = "0079_php_cli"
branch_labels = depends_on = None


def upgrade() -> None:
    op.add_column("contests", sa.Column("identifier_prompt", sa.String(256), nullable=True))
    op.add_column("contest_registrations", sa.Column("participant_identifier", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("contest_registrations", "participant_identifier")
    op.drop_column("contests", "identifier_prompt")
