"""Allow independent homework problem lists without a source set."""
from alembic import op

revision = "0076"
down_revision = "0075"
branch_labels = depends_on = None


def upgrade() -> None:
    op.alter_column("homeworks", "set_id", nullable=True)


def downgrade() -> None:
    op.execute("""DO $$ BEGIN IF EXISTS (
        SELECT FROM homeworks h LEFT JOIN problem_sets s ON h.set_id = s.id
        WHERE s.team_id IS DISTINCT FROM h.team_id
    ) THEN RAISE EXCEPTION 'Independent or organization homework requires 0076';
    END IF; END $$""")
    op.alter_column("homeworks", "set_id", nullable=False)
