"""Submission visibility after the enclosing resource and membership checks."""
from datetime import datetime
from uuid import UUID

from app.access.context import Capability, SubmissionScope
from app.access.decision import AccessDecision
from app.access.filters import ManagementSubmissionFilter
from app.enums import ContestStatus


class SubmissionPolicy:
    @staticmethod
    def contest_scope(decision: AccessDecision) -> SubmissionScope:
        if not decision.allowed:
            return "denied"
        return "all" if decision.can(Capability.VIEW_ALL_SUBMISSIONS) else "own"

    @staticmethod
    def management_filter(*, site_admin: bool, viewer_id: UUID) -> ManagementSubmissionFilter:
        return ManagementSubmissionFilter(
            include_restricted=site_admin,
            code_author_id=None if site_admin else viewer_id,
        )


class VirtualContestPolicy:
    @staticmethod
    def submission_scope(status: ContestStatus, joined: bool) -> SubmissionScope:
        if not joined or status == ContestStatus.SCHEDULED:
            return "denied"
        return "all" if status == ContestStatus.FINISHED else "own"


class HomeworkPolicy:
    @staticmethod
    def submission_scope(task, manager: bool, now: datetime) -> SubmissionScope:
        return "all" if manager or now >= task.due_at else "own"

    @staticmethod
    def can_view_problems(task, manager: bool, now: datetime) -> bool:
        return manager or now >= task.starts_at

    @staticmethod
    def can_submit(task, assigned: bool, now: datetime) -> bool:
        return assigned and now >= task.starts_at and (now < task.due_at or task.allow_late)

    @staticmethod
    def show_editorial(task, manager: bool, now: datetime) -> bool:
        return manager or task.show_editorial or now >= task.due_at
