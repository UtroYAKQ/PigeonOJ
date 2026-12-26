"""Cloud draft endpoint contracts. The URL/context does not confer permission."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DraftLanguage = Literal["cpp17", "python3.12", "java21", "php8.3", "sqlite"]
DraftContextKind = Literal[
    "problems",
    "personal",
    "orgs",
    "teams",
    "problem-sets",
    "team-sets",
    "contests",
    "team-contests",
    "homework",
    "verify",
    "verify-invite",
]
_REQUIRED_IDS: dict[str, set[str]] = {
    "problems": set(),
    "personal": set(),
    "orgs": {"org_id"},
    "teams": {"team_id"},
    "problem-sets": {"set_id"},
    "team-sets": {"team_id", "set_id"},
    "contests": {"contest_id"},
    "team-contests": {"team_id", "contest_id"},
    "homework": {"team_id", "homework_id"},
    "verify": set(),
    "verify-invite": set(),
}


class DraftContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    context: DraftContextKind
    org_id: UUID | None = None
    team_id: UUID | None = None
    set_id: UUID | None = None
    contest_id: UUID | None = None
    homework_id: UUID | None = None

    @model_validator(mode="after")
    def validate_scope(self):
        ids = {"org_id", "team_id", "set_id", "contest_id", "homework_id"}
        if {key for key in ids if getattr(self, key) is not None} != _REQUIRED_IDS[self.context]:
            raise ValueError("草稿上下文参数不合法")
        return self


class DraftWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(max_length=65536, strict=True)

    @field_validator("code")
    @classmethod
    def validate_code(cls, code: str) -> str:
        try:
            valid = "\0" not in code and len(code.encode("utf-8")) <= 65536
        except UnicodeEncodeError:
            valid = False
        if not valid:
            raise ValueError("草稿须为有效 UTF-8 且不超过 64 KiB")
        return code


class DraftOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    updated_at: datetime
