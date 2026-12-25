from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.schemas.community import AuthorBrief


class Preferences(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    solution_comment: bool = True
    plaza_comment: bool = True
    comment_reply: bool = True
    receive: Literal["all", "following", "none"] = "all"


class Counts(BaseModel):
    interaction: int
    private_message: int
    system: int = 0
    total: int


class Notice(BaseModel):
    id: UUID
    kind: str
    created_at: datetime
    read_at: datetime | None
    deleted: bool = False
    author: AuthorBrief | None = None
    title: str | None = None
    content: str | None = None
    problem_id: UUID | None = None
    target_id: UUID | None = None
    comment_id: UUID | None = None


class Location(BaseModel):
    page: int
    parent_id: UUID | None
    reply_page: int


class Send(BaseModel):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    client_message_id: UUID | None = None
    reply_to_id: UUID | None = None


class ReplyPreview(BaseModel):
    id: UUID
    sender_id: UUID
    content: str | None
    image_count: int = 0


class Letter(BaseModel):
    image_count: int = 0
    id: UUID
    sender_id: UUID
    content: str | None
    created_at: datetime
    client_message_id: UUID | None = None
    reply_to: ReplyPreview | None = None


class Thread(BaseModel):
    peer: AuthorBrief
    latest: Letter
    unread: int


class History(BaseModel):
    peer: AuthorBrief
    blocked: bool
    waiting_reply: bool
    is_following: bool
    is_followed_by: bool
    items: list[Letter]


class Announcement(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class SystemNotice(BaseModel):
    id: UUID
    kind: str
    title: str | None
    content: str | None
    team_id: UUID | None
    report_type: str | None
    created_at: datetime
    read_at: datetime | None
