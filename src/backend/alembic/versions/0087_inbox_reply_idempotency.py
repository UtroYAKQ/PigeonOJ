"""Add conversation-scoped replies and durable private-send idempotency."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0087_inbox_reply_idempotency"
down_revision = "0086_sandbox_languages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("client_message_id", postgresql.UUID(), nullable=True))
    op.add_column("messages", sa.Column("request_fingerprint", sa.String(length=64), nullable=True))
    op.add_column("messages", sa.Column("reply_to_id", postgresql.UUID(), nullable=True))
    op.create_unique_constraint("uq_message_sender_client_id", "messages", ["sender_id", "client_message_id"])
    op.create_unique_constraint("uq_message_conversation_id", "messages", ["conversation_id", "id"])
    op.create_foreign_key(
        "fk_message_reply_same_conversation",
        "messages",
        "messages",
        ["conversation_id", "reply_to_id"],
        ["conversation_id", "id"],
    )
    op.create_check_constraint(
        "ck_message_client_fingerprint",
        "messages",
        "(client_message_id IS NULL) = (request_fingerprint IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_message_client_fingerprint", "messages", type_="check")
    op.drop_constraint("fk_message_reply_same_conversation", "messages", type_="foreignkey")
    op.drop_constraint("uq_message_conversation_id", "messages", type_="unique")
    op.drop_constraint("uq_message_sender_client_id", "messages", type_="unique")
    op.drop_column("messages", "reply_to_id")
    op.drop_column("messages", "request_fingerprint")
    op.drop_column("messages", "client_message_id")
