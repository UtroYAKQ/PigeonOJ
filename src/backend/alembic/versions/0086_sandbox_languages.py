"""Consolidate the language execution environment into system_configs.

Keep the legacy language row identity and timestamps in the value so an
explicit downgrade can reconstruct the previous schema without inventing
execution settings. The old table never recorded an updating user.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0086_sandbox_languages"
down_revision = "0085_community_switch_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Alembic runs transactional DDL on PostgreSQL. Refuse an existing canonical
    # row instead of silently merging/overwriting either configuration source.
    # Lock the retiring table against changes while copying and dropping it.
    op.execute("LOCK TABLE sandbox_configs IN ACCESS EXCLUSIVE MODE")
    # Do not finish a migration that the new typed reader would reject. The
    # previous SQL table allowed arbitrary ratios and negative/empty values;
    # an operator must repair these explicitly, never silently weaken limits.
    # Canonicalize only the timezone representation, not the stored instant.
    op.execute("SET LOCAL TIME ZONE 'UTC'")
    op.execute("""
        DO $migration$
        DECLARE invalid_language text;
        BEGIN
            SELECT language INTO invalid_language FROM sandbox_configs
            WHERE length(language) NOT BETWEEN 1 AND 32
                OR NOT (time_ratio > 0 AND time_ratio <= 100)
                OR NOT (memory_ratio > 0 AND memory_ratio <= 100)
                OR memory_min_mb < 0 OR cpu_limit < 0 OR process_limit < 0
                OR output_limit_kb < 0 OR disk_quota_mb < 0 OR cpu_cores < 0
                OR NOT isfinite(created_at) OR NOT isfinite(updated_at)
                OR EXTRACT(YEAR FROM created_at) NOT BETWEEN 1 AND 9999
                OR EXTRACT(YEAR FROM updated_at) NOT BETWEEN 1 AND 9999
            ORDER BY language LIMIT 1;
            IF FOUND THEN
                RAISE EXCEPTION 'Invalid legacy sandbox config for language %; repair before migration',
                    quote_literal(invalid_language);
            END IF;
        END
        $migration$;
    """)
    op.execute("""
        INSERT INTO system_configs
            (id, category, config_key, config_value, description, updated_by, updated_at)
        SELECT gen_random_uuid(), 'sandbox', 'sandbox.languages',
               COALESCE(jsonb_object_agg(language, to_jsonb(s) - 'language'), '{}'::jsonb),
               '语言执行环境配置', NULL, COALESCE(max(updated_at), now())
        FROM sandbox_configs s
    """)
    op.drop_table("sandbox_configs")


def downgrade() -> None:
    # Reject missing/malformed data instead of silently restoring defaults.
    # Explicit JSON nulls are permitted only for the old nullable columns.
    op.execute("""
        DO $migration$
        DECLARE
            settings jsonb;
            fields CONSTANT text[] := ARRAY[
                'id', 'created_at', 'updated_at', 'cpu_limit', 'time_ratio',
                'memory_ratio', 'memory_min_mb', 'process_limit', 'filesystem_readonly',
                'output_limit_kb', 'disk_quota_mb', 'cpu_cores', 'network_enabled', 'is_enabled'
            ];
        BEGIN
            SELECT config_value INTO STRICT settings FROM system_configs
            WHERE category = 'sandbox' AND config_key = 'sandbox.languages'
            FOR UPDATE;
            IF jsonb_typeof(settings) <> 'object' THEN
                RAISE EXCEPTION 'Malformed sandbox.languages object';
            END IF;
            IF EXISTS (
                SELECT 1 FROM jsonb_each(settings) AS lang(language, value)
                WHERE CASE WHEN jsonb_typeof(value) = 'object' THEN
                    NOT (value ?& fields) OR value - fields <> '{}'::jsonb
                ELSE true END
            ) THEN
                RAISE EXCEPTION 'Malformed sandbox.languages entry';
            END IF;
        END
        $migration$;
    """)
    # Restore the exact pre-0086 schema, including defaults and uniqueness.
    now = sa.text("now()")
    op.create_table(
        "sandbox_configs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("language", sa.String(32), nullable=False, unique=True),
        sa.Column("cpu_limit", sa.Integer()),
        sa.Column("time_ratio", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("memory_ratio", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("memory_min_mb", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("process_limit", sa.Integer()),
        sa.Column("filesystem_readonly", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("output_limit_kb", sa.Integer()),
        sa.Column("disk_quota_mb", sa.Integer()),
        sa.Column("cpu_cores", sa.Integer()),
        sa.Column("network_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    op.execute("""
        INSERT INTO sandbox_configs
            (id, language, cpu_limit, time_ratio, memory_ratio, memory_min_mb, process_limit,
             filesystem_readonly, output_limit_kb, disk_quota_mb, cpu_cores, network_enabled,
             is_enabled, created_at, updated_at)
        SELECT s.id, lang.language, s.cpu_limit, s.time_ratio, s.memory_ratio, s.memory_min_mb,
               s.process_limit, s.filesystem_readonly, s.output_limit_kb, s.disk_quota_mb,
               s.cpu_cores, s.network_enabled, s.is_enabled, s.created_at, s.updated_at
        FROM jsonb_each((SELECT config_value FROM system_configs
                        WHERE category = 'sandbox' AND config_key = 'sandbox.languages')) AS lang(language, value)
        CROSS JOIN LATERAL jsonb_populate_record(NULL::sandbox_configs, lang.value) AS s
    """)
    # The old schema cannot represent updated_by. All per-language settings,
    # timestamps and identities survive; no second live configuration remains.
    op.execute("""
        DELETE FROM system_configs WHERE category = 'sandbox' AND config_key = 'sandbox.languages'
    """)
