"""Native SQLite problems and staged private standards."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0077"
down_revision = "0076"
branch_labels = depends_on = None


def upgrade() -> None:
    op.add_column("problems", sa.Column("sqlite_standards", JSONB))
    op.add_column("problems", sa.Column("pending_sqlite_standards", JSONB))
    op.add_column("submissions", sa.Column("sqlite_revision", sa.Integer()))
    op.alter_column("test_cases", "expected_output_oss_id", nullable=True)
    op.execute("""INSERT INTO sandbox_configs
        (id, language, memory_min_mb, output_limit_kb, cpu_cores, process_limit, disk_quota_mb)
        VALUES (gen_random_uuid(), 'sqlite', 128, 5120, 1, 1, 32)
        ON CONFLICT (language) DO NOTHING""")


def downgrade() -> None:
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM problems WHERE sqlite_standards IS NOT NULL OR pending_sqlite_standards IS NOT NULL
        UNION ALL SELECT 1 FROM test_cases WHERE expected_output_oss_id IS NULL)
        THEN RAISE EXCEPTION 'SQLite problems require 0077';
        END IF; END $$""")
    op.execute("DELETE FROM sandbox_configs WHERE language='sqlite'")
    op.alter_column("test_cases", "expected_output_oss_id", nullable=False)
    op.drop_column("submissions", "sqlite_revision")
    for column in ("pending_sqlite_standards", "sqlite_standards"):
        op.drop_column("problems", column)
