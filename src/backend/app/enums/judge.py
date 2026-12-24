"""判题域枚举。"""
from __future__ import annotations

from enum import StrEnum


class SubmitType(StrEnum):
    HOMEWORK = "homework"
    PRACTICE = "practice"
    CONTEST = "contest"
    VERIFY = "verify"


class SubmissionContextType(StrEnum):
    """提交发生的题库上下文来源（与 submit_type 正交，docs/contracts.md §10）。

    global=全站入口 / org=组织题库入口 / team=团队空间或团队赛入口。
    题目自身归属（全站/组织）由 problems.org_id 表达，不由此字段重复。
    """

    PERSONAL = "personal"
    GLOBAL = "global"
    ORG = "org"
    TEAM = "team"


class SubmissionStatus(StrEnum):
    PENDING = "pending"
    JUDGING = "judging"
    ACCEPTED = "accepted"
    WRONG_ANSWER = "wrong_answer"
    TIME_LIMIT_EXCEEDED = "time_limit_exceeded"
    MEMORY_LIMIT_EXCEEDED = "memory_limit_exceeded"
    OUTPUT_LIMIT_EXCEEDED = "output_limit_exceeded"
    RUNTIME_ERROR = "runtime_error"
    COMPILE_ERROR = "compile_error"
    SYSTEM_ERROR = "system_error"
