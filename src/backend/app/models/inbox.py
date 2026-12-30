from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    comment_id: Mapped[UUID] = mapped_column(ForeignKey("comments.id"))
    kind: Mapped[str] = mapped_column(String(24))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        UniqueConstraint("user_id", "comment_id"),
        Index("ix_notice_user_time", "user_id", "created_at", "id"),
        CheckConstraint("kind in ('solution_comment','plaza_comment','comment_reply')"),
    )


class InboxSettings(Base):
    __tablename__ = "inbox_settings"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    solution_comment: Mapped[bool] = mapped_column(server_default="true")
    plaza_comment: Mapped[bool] = mapped_column(server_default="true")
    comment_reply: Mapped[bool] = mapped_column(server_default="true")
    receive: Mapped[str] = mapped_column(String(12), server_default="all")
    __table_args__ = (CheckConstraint("receive in ('all','following','none')"),)


class Block(Base):
    __tablename__ = "user_blocks"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    peer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    __table_args__ = (CheckConstraint("user_id <> peer_id"),)


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    a: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    b: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    last_seq: Mapped[int] = mapped_column(BigInteger, server_default="0")
    __table_args__ = (
        UniqueConstraint("a", "b"),
        CheckConstraint("a < b"),
    )


class Member(Base):
    __tablename__ = "conversation_members"
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    last_read: Mapped[int] = mapped_column(BigInteger, server_default="0")
    __table_args__ = (Index("ix_member_user", "user_id", "conversation_id"),)


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id"))
    sender_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    client_message_id: Mapped[UUID | None]
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    reply_to_id: Mapped[UUID | None]
    content: Mapped[str] = mapped_column(Text)
    image_keys: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    removed: Mapped[bool] = mapped_column(server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())
    __table_args__ = (
        Index("ix_message_thread", "conversation_id", "seq"),
        UniqueConstraint("sender_id", "client_message_id", name="uq_message_sender_client_id"),
        UniqueConstraint("conversation_id", "id", name="uq_message_conversation_id"),
        ForeignKeyConstraint(
            ("conversation_id", "reply_to_id"),
            ("messages.conversation_id", "messages.id"),
            name="fk_message_reply_same_conversation",
        ),
        CheckConstraint(
            "(client_message_id IS NULL) = (request_fingerprint IS NULL)",
            name="ck_message_client_fingerprint",
        ),
    )


class SystemEvent(Base):
    __tablename__ = "system_events"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(24))
    source_id: Mapped[UUID | None]
    publisher_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str | None] = mapped_column(String(120))
    content: Mapped[str | None] = mapped_column(Text)
    team_id: Mapped[UUID | None]
    report_type: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "kind in ('team_join_requested','team_join_approved','team_join_rejected','report_handled','report_ignored','system_notice')"
        ),
        Index("uq_system_events_source_result", "source_id", unique=True,
              postgresql_where=(kind != "team_join_requested")),
        Index("uq_system_events_source_request", "source_id", unique=True,
              postgresql_where=(kind == "team_join_requested")),
    )


class SystemReceipt(Base):
    __tablename__ = "system_receipts"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    event_id: Mapped[UUID] = mapped_column(ForeignKey("system_events.id"), primary_key=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_system_receipts_user_read", "user_id", "read_at"),)
