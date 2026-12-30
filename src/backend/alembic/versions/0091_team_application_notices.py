"""Allow one join-request notice and one review result per application."""
from alembic import op

revision = "0091_team_application_notices"
down_revision = "0089_user_code_drafts"
branch_labels = depends_on = None


def upgrade():
    op.drop_constraint("system_events_kind_check", "system_events", type_="check")
    op.create_check_constraint(
        "system_events_kind_check", "system_events",
        "kind IN ('team_join_requested','team_join_approved','team_join_rejected','report_handled','report_ignored','system_notice')",
    )
    op.drop_constraint("system_events_source_id_key", "system_events", type_="unique")
    op.execute("CREATE UNIQUE INDEX uq_system_events_source_result ON system_events (source_id) WHERE kind <> 'team_join_requested'")
    op.execute("CREATE UNIQUE INDEX uq_system_events_source_request ON system_events (source_id) WHERE kind = 'team_join_requested'")


def downgrade():
    # Preserve receipts and their read state; the older UI can show these as plain notices.
    op.execute("UPDATE system_events SET kind='system_notice', source_id=NULL, team_id=NULL WHERE kind='team_join_requested'")
    op.drop_index("uq_system_events_source_request", table_name="system_events")
    op.drop_index("uq_system_events_source_result", table_name="system_events")
    op.create_unique_constraint("system_events_source_id_key", "system_events", ["source_id"])
    op.drop_constraint("system_events_kind_check", "system_events", type_="check")
    op.create_check_constraint(
        "system_events_kind_check", "system_events",
        "kind IN ('team_join_approved','team_join_rejected','report_handled','report_ignored','system_notice')",
    )
