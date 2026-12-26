"""Create the resource catalog and transactional source projections.

Install triggers before any cursor-based backfill. No bucket IO, business-row
rewrite, or physical deletion occurs during schema migration.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, UUID

from app.data.storage_catalog_v1 import initialize_state, install, uninstall
from app.settings.config import get_settings

revision = "0088_storage_catalog"
down_revision = "0087_inbox_reply_idempotency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "storage_objects",
        sa.Column("object_key", sa.Text(), primary_key=True),
        sa.Column("base_key", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("size", sa.BigInteger()),
        sa.Column("last_modified", sa.DateTime(timezone=True)),
        sa.Column("touched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("state", sa.Text(), server_default="unknown", nullable=False),
        sa.Column("etag", sa.Text()),
        sa.Column("cleanup_requested_by", UUID()),
        sa.Column("cleanup_request_id", sa.Text()),
        sa.Column("cleanup_requested_at", sa.DateTime(timezone=True)),
        sa.Column("cleanup_completed_by", UUID()),
        sa.Column("cleanup_completion_request_id", sa.Text()),
        sa.Column("cleanup_completed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("state IN ('unknown','present','deleting','deleted')", name="ck_storage_state"),
        sa.CheckConstraint("size IS NULL OR size >= 0", name="ck_storage_size"),
    )
    op.create_index("ix_storage_object_base", "storage_objects", ["base_key"])
    op.create_index("ix_storage_object_sort", "storage_objects", ["last_modified", "object_key"])
    op.create_table(
        "storage_references",
        sa.Column("object_key", sa.Text(), sa.ForeignKey("storage_objects.object_key"), primary_key=True),
        sa.Column("source_type", sa.Text(), primary_key=True),
        sa.Column("source_id", UUID(), primary_key=True),
    )
    op.create_index("ix_storage_reference_source", "storage_references", ["source_type", "source_id"])
    op.create_table(
        "storage_catalog_state",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("references_complete", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("metadata_complete", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("scanned_at", sa.DateTime(timezone=True)),
        sa.Column("cursor", sa.Text()),
        sa.Column("ref_table", sa.Integer(), server_default="0", nullable=False),
        sa.Column("ref_cursor", UUID()),
        sa.Column("owned_origins", ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.CheckConstraint("id=1", name="ck_storage_catalog_singleton"),
    )
    initialize_state(op.get_bind(), get_settings().storage_public_origins)
    install(op.get_bind())


def downgrade() -> None:
    uninstall(op.get_bind())
    op.drop_table("storage_references")
    op.drop_table("storage_objects")
    op.drop_table("storage_catalog_state")
