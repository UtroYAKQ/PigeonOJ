from uuid import UUID
from datetime import datetime
from app.access import SubmissionScope
from pydantic import BaseModel, Field, AwareDatetime, ConfigDict


class HomeworkCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=128)
    set_id: UUID
    instructions: str = Field(default="", max_length=4000)
    starts_at: AwareDatetime | None = None
    due_at: AwareDatetime
    allow_late: bool = False
    show_editorial: bool = False


class HomeworkSummary(HomeworkCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    starts_at: AwareDatetime


class HomeworkItem(BaseModel):
    id: UUID
    title: str


class HomeworkProgress(BaseModel):
    user_id: UUID
    nickname: str
    scores: dict[UUID, int] = Field(default_factory=dict)
    solved: set[UUID] = Field(default_factory=set)
    late: bool = False


class HomeworkDetail(HomeworkSummary):
    problems: list[HomeworkItem]
    members: list[HomeworkProgress]
    can_manage: bool
    submissions_scope: SubmissionScope
    server_now: datetime
    can_submit: bool


class HomeworkAttempt(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    user_id: UUID
    nickname: str
    problem_id: UUID
    status: str
    score: int
    time_used_ms: int | None
    memory_used_kb: int | None
    language: str
    is_late: bool
    created_at: datetime
