"""Private, per-user cloud editor drafts. One row per problem and language."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class UserCodeDraft(Base):
    __tablename__ = "user_code_drafts"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    problem_id: Mapped[UUID] = mapped_column(ForeignKey("problems.id", ondelete="CASCADE"), primary_key=True)
    language: Mapped[str] = mapped_column(String(16), primary_key=True)
    code: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())

    __table_args__ = (
        CheckConstraint("octet_length(code) <= 65536", name="ck_user_code_drafts_size"),
        CheckConstraint(
            "language IN ('cpp17','python3.12','java21','php8.3','sqlite')",
            name="ck_user_code_drafts_language",
        ),
    )
