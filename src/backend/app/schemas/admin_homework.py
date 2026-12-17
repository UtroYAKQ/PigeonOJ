"""站点后台作业只读契约；不包含代码、邮件或学员账户信息。"""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

HomeworkStatus = Literal["upcoming", "active", "ended"]


class AdminHomeworkSummary(BaseModel):
    id: UUID
    title: str
    team_id: UUID
    team_name: str
    starts_at: datetime
    due_at: datetime
    allow_late: bool
    status: HomeworkStatus
    problem_count: int
    assigned_count: int
    submitted_count: int
    completed_count: int


class AdminHomeworkDetail(AdminHomeworkSummary):
    instructions: str


class AdminHomeworkStudent(BaseModel):
    user_id: UUID
    nickname: str
    submitted_problems: int
    solved_problems: int
    submission_count: int
    late: bool
    last_submitted_at: datetime | None
