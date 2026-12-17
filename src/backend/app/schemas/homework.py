from uuid import UUID
from datetime import datetime
from app.access import SubmissionScope
from app.enums import TeamStatus
from pydantic import BaseModel, Field, AwareDatetime, ConfigDict, model_validator


class HomeworkFields(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=128)
    instructions: str = Field(default="", max_length=4000)
    starts_at: AwareDatetime | None = None
    due_at: AwareDatetime
    allow_late: bool = False
    show_editorial: bool = False


class HomeworkCreate(HomeworkFields):
    model_config = ConfigDict(extra="forbid")
    org_set_id: UUID | None = None
    problem_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_source(self):
        if (self.org_set_id is None) == (self.problem_ids is None):
            raise ValueError("请选择组织题单或自主组题，不能同时选择")
        if self.problem_ids and len(set(self.problem_ids)) != len(self.problem_ids):
            raise ValueError("作业题目不能重复")
        return self


class HomeworkSummary(HomeworkFields):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    set_id: UUID | None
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


class HomeworkStanding(HomeworkProgress):
    rank: int


class HomeworkAdminSummary(HomeworkSummary):
    """团队作业管理视图条目（admin，免成员门）：附题目数与在册成员数。"""

    problem_count: int = 0
    member_count: int = 0


class AdminHomeworkRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    team_id: UUID
    team_name: str
    team_status: TeamStatus
    org_name: str | None
    creator_nickname: str
    starts_at: AwareDatetime
    due_at: AwareDatetime
    allow_late: bool
    show_editorial: bool
    problem_count: int
    member_count: int


class AdminHomeworkProblem(HomeworkItem):
    org_id: UUID | None


class AdminHomeworkDetail(AdminHomeworkRow):
    instructions: str
    problems: list[AdminHomeworkProblem]


class AdminHomeworkUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starts_at: AwareDatetime | None = None
    due_at: AwareDatetime | None = None
    allow_late: bool | None = None
    show_editorial: bool | None = None

    @model_validator(mode="after")
    def check_changes(self):
        if not self.model_fields_set or any(getattr(self, key) is None for key in self.model_fields_set):
            raise ValueError("请提供有效的作业设置")
        return self


class HomeworkDetail(HomeworkSummary):
    problems: list[HomeworkItem]
    members: list[HomeworkProgress]
    member_count: int | None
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
