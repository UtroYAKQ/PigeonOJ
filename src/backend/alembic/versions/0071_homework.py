"""Team homework and pre-contest testing."""
from alembic import op

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE homeworks (
            id uuid PRIMARY KEY, team_id uuid NOT NULL REFERENCES teams(id),
            creator_id uuid NOT NULL REFERENCES users(id), set_id uuid NOT NULL REFERENCES problem_sets(id),
            title varchar(128) NOT NULL, instructions text NOT NULL,
            starts_at timestamptz NOT NULL, due_at timestamptz NOT NULL, allow_late boolean NOT NULL,
            show_editorial boolean NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_homework_window CHECK (starts_at < due_at)
        )
    """)
    op.execute("CREATE INDEX ix_homeworks_team_created ON homeworks(team_id, created_at)")
    op.execute("""CREATE TABLE homework_problems (
        homework_id uuid REFERENCES homeworks(id), problem_id uuid REFERENCES problems(id),
        position integer NOT NULL, PRIMARY KEY(homework_id, problem_id))""")
    op.execute("""CREATE TABLE homework_members (
        homework_id uuid REFERENCES homeworks(id), user_id uuid REFERENCES users(id),
        feedback text, PRIMARY KEY(homework_id, user_id))""")
    op.execute("""ALTER TABLE submissions
        ADD COLUMN homework_id uuid REFERENCES homeworks(id),
        ADD COLUMN is_late boolean NOT NULL DEFAULT false,
        ADD COLUMN contest_phase varchar(8),
        ADD CONSTRAINT ck_submission_homework CHECK ((submit_type = 'homework' AND homework_id IS NOT NULL AND context_type = 'team'
AND contest_id IS NULL AND verification_id IS NULL) OR
(submit_type <> 'homework' AND homework_id IS NULL AND NOT is_late))""")
    op.execute("""UPDATE submissions SET contest_phase =
        CASE WHEN is_after_contest THEN 'post' ELSE 'official' END WHERE submit_type = 'contest'""")
    op.execute("""ALTER TABLE submissions DROP COLUMN is_after_contest,
        ADD CONSTRAINT ck_submission_phase CHECK ((submit_type = 'contest' AND contest_phase IS NOT NULL AND contest_phase IN ('pre','official','post')) OR (submit_type <> 'contest' AND contest_phase IS NULL))""")
    op.execute("CREATE INDEX ix_submissions_homework_user ON submissions(homework_id, user_id)")


def downgrade() -> None:
    # Do not silently discard assignment history or expose test submissions.
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT FROM homeworks)
        OR EXISTS (SELECT FROM submissions WHERE contest_phase = 'pre')
        THEN RAISE EXCEPTION 'Archive homework and pre-contest data before downgrade'; END IF; END $$""")
    op.execute("ALTER TABLE submissions ADD COLUMN is_after_contest boolean NOT NULL DEFAULT false")
    op.execute("UPDATE submissions SET is_after_contest = true WHERE contest_phase = 'post'")
    op.execute("ALTER TABLE submissions DROP COLUMN homework_id, DROP COLUMN is_late, DROP COLUMN contest_phase")
    op.drop_table("homework_members")
    op.drop_table("homework_problems")
    op.drop_table("homeworks")
