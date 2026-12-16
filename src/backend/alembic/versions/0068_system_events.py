"""System notifications and per-user read state."""

from alembic import op

revision = "0068"
down_revision = "0067"


def upgrade():
    op.execute("""
        CREATE TABLE system_events (
            id UUID PRIMARY KEY,
            kind VARCHAR(24) NOT NULL CHECK (kind IN (
                'team_join_approved','team_join_rejected','report_handled','report_ignored','system_notice'
            )),
            source_id UUID UNIQUE,
            publisher_id UUID REFERENCES users(id),
            title VARCHAR(120),
            content TEXT,
            team_id UUID,
            report_type VARCHAR(32),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE TABLE system_receipts (
            user_id UUID REFERENCES users(id),
            event_id UUID REFERENCES system_events(id),
            read_at TIMESTAMPTZ,
            PRIMARY KEY (user_id, event_id)
        )
    """)
    op.create_index("ix_system_receipts_user_read", "system_receipts", ["user_id", "read_at"])


def downgrade():
    op.drop_table("system_receipts")
    op.drop_table("system_events")
