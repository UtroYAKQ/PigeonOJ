"""Personal virtual contest sessions."""
from alembic import op

revision = "0074"
down_revision = "0073"
branch_labels = depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE contest_virtual_sessions (
        id uuid PRIMARY KEY, contest_id uuid NOT NULL REFERENCES contests(id),
        user_id uuid NOT NULL REFERENCES users(id), start_time timestamptz NOT NULL,
        end_time timestamptz NOT NULL, finished_at timestamptz, penalty_factor integer NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT ck_virtual_window CHECK (start_time < end_time))""")
    op.execute("CREATE INDEX ix_virtual_user_start ON contest_virtual_sessions(user_id, start_time)")
    op.execute("""ALTER TABLE submissions DROP CONSTRAINT ck_submission_phase,
        ADD COLUMN virtual_session_id uuid REFERENCES contest_virtual_sessions(id),
        ADD CONSTRAINT ck_submission_phase CHECK ((virtual_session_id IS NULL AND ((submit_type = 'contest' AND contest_phase IS NOT NULL AND contest_phase IN ('pre','official','post')) OR (submit_type <> 'contest' AND contest_phase IS NULL))) OR (virtual_session_id IS NOT NULL AND contest_id IS NOT NULL AND submit_type = 'contest' AND contest_phase IS NOT NULL AND contest_phase = 'virtual'))""")
    op.execute("CREATE INDEX ix_submissions_virtual_session_id ON submissions(virtual_session_id)")


def downgrade() -> None:
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT FROM contest_virtual_sessions)
        THEN RAISE EXCEPTION 'Archive virtual sessions before downgrade'; END IF; END $$""")
    op.execute("""ALTER TABLE submissions DROP CONSTRAINT ck_submission_phase,
        DROP COLUMN virtual_session_id, ADD CONSTRAINT ck_submission_phase CHECK ((submit_type = 'contest' AND contest_phase IS NOT NULL AND contest_phase IN ('pre','official','post')) OR (submit_type <> 'contest' AND contest_phase IS NULL))""")
    op.drop_table("contest_virtual_sessions")
