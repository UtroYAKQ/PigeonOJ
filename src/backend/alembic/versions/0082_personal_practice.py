"""Separate personal practice from team submissions."""
from alembic import op

revision = "0082_personal_practice"
down_revision = "0081_contest_invites"

OLD = "(context_type = 'global' AND context_org_id IS NULL AND context_team_id IS NULL) OR (context_type = 'org' AND context_org_id IS NOT NULL AND context_team_id IS NULL) OR (context_type = 'team' AND context_team_id IS NOT NULL)"
PERSONAL = "(context_type = 'personal' AND submit_type = 'practice' AND context_team_id IS NULL AND context_org_id IS NULL AND contest_id IS NULL AND homework_id IS NULL AND verification_id IS NULL) OR "


def _replace(condition):
    op.drop_constraint("ck_submissions_context", "submissions", type_="check")
    op.create_check_constraint("ck_submissions_context", "submissions", condition)


def upgrade():
    _replace(PERSONAL + OLD)


def downgrade():
    # Never silently expose personal submissions as global practice.
    _replace(OLD)
