from uuid import UUID
from datetime import datetime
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


class HomeworkFeedback(BaseModel):
    feedback: str = Field(max_length=2000)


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
    feedback: str | None
    scores: dict[UUID, int] = Field(default_factory=dict)
    solved: set[UUID] = Field(default_factory=set)
    late: bool = False


class HomeworkDetail(HomeworkSummary):
    problems: list[HomeworkItem]
    members: list[HomeworkProgress]
    can_manage: bool
    can_submit: bool


class HomeworkAttempt(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    problem_id: UUID
    status: str
    score: int
    language: str
    is_late: bool
    created_at: datetime
