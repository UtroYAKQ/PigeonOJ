"""Add membership to virtual contests, preserving previous personal attempts."""
from alembic import op

revision = "0075"
down_revision = "0074"
branch_labels = depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE contest_virtual_participants (
        session_id uuid NOT NULL REFERENCES contest_virtual_sessions(id),
        user_id uuid NOT NULL REFERENCES users(id),
        joined_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (session_id, user_id)
    )""")
    op.execute("""INSERT INTO contest_virtual_participants (session_id, user_id, joined_at)
                  SELECT id, user_id, created_at FROM contest_virtual_sessions""")
    op.execute("""CREATE INDEX ix_virtual_participant_user
                  ON contest_virtual_participants(user_id, session_id)""")


def downgrade() -> None:
    # 0072 cannot enforce a future start, or represent another participant.
    op.execute("""DO $$ BEGIN IF EXISTS (
        SELECT FROM contest_virtual_participants p
        JOIN contest_virtual_sessions s ON s.id = p.session_id
        WHERE p.user_id <> s.user_id OR s.start_time > now()
    ) THEN RAISE EXCEPTION 'Scheduled or shared virtual contests require 0075';
    END IF; END $$""")
    op.drop_table("contest_virtual_participants")
