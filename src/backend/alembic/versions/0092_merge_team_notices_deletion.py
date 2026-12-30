"""Merge independently deployable team-notice and deletion-guard migrations."""

revision = "0092_merge_team_notices_deletion"
down_revision = ("0090_deletion_guards", "0091_team_application_notices")
branch_labels = depends_on = None


def upgrade():
    pass


def downgrade():
    pass
