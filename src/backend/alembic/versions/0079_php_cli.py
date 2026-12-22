"""Seed the opt-in PHP 8.3 CLI sandbox; existing problem scopes do not change."""
from alembic import op

revision = "0079_php_cli"
down_revision = "0078"
branch_labels = depends_on = None


def upgrade() -> None:
    op.execute("""INSERT INTO sandbox_configs
        (id, language, time_ratio, memory_ratio, memory_min_mb, output_limit_kb,
         cpu_cores, process_limit, disk_quota_mb)
        VALUES (gen_random_uuid(), 'php8.3', 2, 2, 64, 5120, 1, 16, 32)
        ON CONFLICT (language) DO NOTHING""")


def downgrade() -> None:
    # An older backend cannot serve an explicitly PHP-enabled problem.
    op.execute("""DO $$ BEGIN IF EXISTS (
        SELECT 1 FROM problems WHERE allowed_languages ? 'php8.3'
                                  OR pending_languages ? 'php8.3'
        UNION ALL SELECT 1 FROM submissions WHERE language = 'php8.3'
    ) THEN RAISE EXCEPTION 'PHP problems/submissions require 0079_php_cli';
    END IF; END $$""")
    op.execute("DELETE FROM sandbox_configs WHERE language = 'php8.3'")
