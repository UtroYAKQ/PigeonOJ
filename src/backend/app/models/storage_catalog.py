"""Durable metadata and source edges. Payloads remain in object storage."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class StorageObject(Base):
    __tablename__ = "storage_objects"
    object_key: Mapped[str] = mapped_column(Text, primary_key=True)
    base_key: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    size: Mapped[int | None] = mapped_column(BigInteger)
    last_modified: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    touched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    state: Mapped[str] = mapped_column(Text, server_default="unknown")
    etag: Mapped[str | None] = mapped_column(Text)
    cleanup_requested_by: Mapped[UUID | None]
    cleanup_request_id: Mapped[str | None] = mapped_column(Text)
    cleanup_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cleanup_completed_by: Mapped[UUID | None]
    cleanup_completion_request_id: Mapped[str | None] = mapped_column(Text)
    cleanup_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("state IN ('unknown','present','deleting','deleted')", name="ck_storage_state"),
        CheckConstraint("size IS NULL OR size >= 0", name="ck_storage_size"),
        Index("ix_storage_object_base", "base_key"),
        Index("ix_storage_object_sort", "last_modified", "object_key"),
    )


class StorageReference(Base):
    __tablename__ = "storage_references"
    object_key: Mapped[str] = mapped_column(ForeignKey("storage_objects.object_key"), primary_key=True)
    source_type: Mapped[str] = mapped_column(Text, primary_key=True)
    source_id: Mapped[UUID] = mapped_column(primary_key=True)
    __table_args__ = (Index("ix_storage_reference_source", "source_type", "source_id"),)


class StorageCatalogState(Base):
    __tablename__ = "storage_catalog_state"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    references_complete: Mapped[bool] = mapped_column(server_default=text("false"))
    metadata_complete: Mapped[bool] = mapped_column(server_default=text("false"))
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cursor: Mapped[str | None] = mapped_column(Text)
    ref_table: Mapped[int] = mapped_column(server_default=text("0"))
    ref_cursor: Mapped[UUID | None]
    owned_origins: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'::text[]"))
    __table_args__ = (CheckConstraint("id = 1", name="ck_storage_catalog_singleton"),)
