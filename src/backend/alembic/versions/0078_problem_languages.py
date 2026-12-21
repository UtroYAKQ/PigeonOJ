"""Per-problem language selection."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0078"
down_revision = "0077"
branch_labels = depends_on = None


def upgrade() -> None:
    op.add_column("problems", sa.Column("allowed_languages", JSONB, nullable=False, server_default=sa.text("""'"default"'::jsonb""")))
    op.add_column("problems", sa.Column("pending_languages", JSONB))
    op.execute("""UPDATE problems SET allowed_languages = '"sql"'::jsonb
                  WHERE sqlite_standards IS NOT NULL OR pending_sqlite_standards IS NOT NULL
                     OR EXISTS (SELECT 1 FROM test_cases tc WHERE tc.problem_id = problems.id
                                AND tc.expected_output_oss_id IS NULL AND problems.pending_case_ids ? tc.id::text)""")


def downgrade() -> None:
    op.drop_column("problems", "pending_languages")
    op.drop_column("problems", "allowed_languages")
