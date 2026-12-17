"""Add an optional public affiliation to user profiles."""

import sqlalchemy as sa
from alembic import op

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("affiliation", sa.String(80), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "affiliation")
