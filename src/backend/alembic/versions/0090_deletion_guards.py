"""Protect concurrent contest submissions and polymorphic problem references."""

from alembic import op

revision = "0090_deletion_guards"
down_revision = "0089_user_code_drafts"
branch_labels = depends_on = None


def upgrade():
    # Preserve legacy rows without scanning or rewriting submission history.
    op.execute("""ALTER TABLE submissions ADD CONSTRAINT fk_submissions_contest
                  FOREIGN KEY (contest_id) REFERENCES contests(id) NOT VALID""")
    op.execute("""
        CREATE FUNCTION lock_problem_target() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM 1 FROM problems WHERE id = NEW.target_id FOR KEY SHARE;
            IF NOT FOUND THEN
                RAISE foreign_key_violation USING MESSAGE = 'missing problem target';
            END IF;
            RETURN NEW;
        END $$""")
    for table in ("comments", "reports"):
        op.execute(f"""CREATE TRIGGER guard_problem_target
            BEFORE INSERT OR UPDATE OF target_id, target_type ON {table}
            FOR EACH ROW WHEN (NEW.target_type = 'problem')
            EXECUTE FUNCTION lock_problem_target()""")


def downgrade():
    for table in ("comments", "reports"):
        op.execute(f"DROP TRIGGER guard_problem_target ON {table}")
    op.execute("DROP FUNCTION lock_problem_target()")
    op.drop_constraint("fk_submissions_contest", "submissions", type_="foreignkey")
