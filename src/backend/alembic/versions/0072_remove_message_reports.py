"""Remove private-message reports and their result notifications."""

from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None

_CONSTRAINT = "ck_reports_no_message"
_MESSAGE_REPORT_EVENT = "report_type = 'message' AND kind IN ('report_handled', 'report_ignored')"


def upgrade() -> None:
    # Enforce the constraint on new writes before removing old rows.
    op.execute(f"ALTER TABLE reports ADD CONSTRAINT {_CONSTRAINT} CHECK (target_type <> 'message') NOT VALID")
    op.execute(f"""
        DELETE FROM system_receipts
        WHERE event_id IN (SELECT id FROM system_events WHERE {_MESSAGE_REPORT_EVENT})
    """)
    op.execute(f"DELETE FROM system_events WHERE {_MESSAGE_REPORT_EVENT}")
    op.execute("DELETE FROM reports WHERE target_type = 'message'")
    op.execute(f"ALTER TABLE reports VALIDATE CONSTRAINT {_CONSTRAINT}")


def downgrade() -> None:
    # The deleted report and notification records are not restored.
    op.drop_constraint(_CONSTRAINT, "reports", type_="check")
