"""Permanent deletion for site administrators. Never remove storage objects."""

from typing import Literal
from uuid import UUID

from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT
from app.enums import CaseStatus, ContestStatus, ProblemStatus
from app.models.admin import Report
from app.models.code_draft import UserCodeDraft
from app.models.community import Comment, Solution
from app.models.contest import (
    Contest,
    ContestBoardSnapshot,
    ContestInviteGrant,
    ContestProblem,
    ContestRanking,
    ContestRegistration,
    VirtualSession,
)
from app.models.judge import Submission
from app.models.problem import (
    Problem,
    ProblemCounter,
    ProblemTagRelation,
    ProblemVerification,
    TestCase,
    UserProblemBookmark,
)
from app.models.problem_set import ProblemSet, ProblemSetItem
from app.models.team import Homework, HomeworkProblem, TeamProblemRef, TeamUserProblemStat

DeletionKind = Literal["problems", "problem-sets", "contests"]
_MODELS = {"problems": Problem, "problem-sets": ProblemSet, "contests": Contest}
_LINKS = {
    "problems": ProblemTagRelation.problem_id,
    "problem-sets": ProblemSetItem.problem_set_id,
    "contests": ContestProblem.contest_id,
}


def _eligible(kind: DeletionKind):
    if kind == "problem-sets":
        copy = aliased(ProblemSet)
        return select(ProblemSet.id).where(
            ~exists().where(copy.source_set_id == ProblemSet.id),
            ~exists().where(Homework.set_id == ProblemSet.id),
        )
    if kind == "contests":
        return select(Contest.id).where(
            Contest.status == ContestStatus.SCHEDULED,
            Contest.start_time > func.clock_timestamp(),
            Contest.board_frozen.is_(False),
            Contest.frozen_at.is_(None),
            *(
                ~exists().where(table.contest_id == Contest.id)
                for table in (
                    ContestRegistration,
                    ContestInviteGrant,
                    ContestRanking,
                    ContestBoardSnapshot,
                    VirtualSession,
                    Submission,
                )
            ),
        )
    return select(Problem.id).where(
        Problem.status == ProblemStatus.DRAFT,
        Problem.published_at.is_(None),
        Problem.verified_at.is_(None),
        Problem.verified_by.is_(None),
        Problem.pending_verified.is_(False),
        Problem.cases_revision == 0,
        Problem.case_status == CaseStatus.EMPTY,
        func.jsonb_array_length(Problem.active_case_ids) == 0,
        or_(
            Problem.pending_case_ids.is_(None),
            Problem.pending_case_ids == [],
            func.jsonb_typeof(Problem.pending_case_ids) == "null",
        ),
        ~exists().where(
            ProblemCounter.problem_id == Problem.id,
            or_(
                ProblemCounter.submission_count != 0,
                ProblemCounter.accepted_count != 0,
            ),
        ),
        *(
            ~exists().where(table.problem_id == Problem.id)
            for table in (
                Submission,
                TestCase,
                ProblemVerification,
                Solution,
                UserCodeDraft,
                UserProblemBookmark,
                ContestProblem,
                ContestRanking,
                ProblemSetItem,
                TeamProblemRef,
                TeamUserProblemStat,
                HomeworkProblem,
            )
        ),
        *(
            ~exists().where(table.target_type == "problem", table.target_id == Problem.id)
            for table in (Comment, Report)
        ),
    )


def _conflict():
    return APIError(RESOURCE_STATE_CONFLICT, "当前状态或关联记录不允许删除", 409)


class DeletionService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def eligible(self, kind: DeletionKind, ids: list[UUID]) -> list[UUID]:
        model = _MODELS[kind]
        return list(await self.db.scalars(_eligible(kind).where(model.id.in_(ids))))

    async def remove(self, kind: DeletionKind, item_id: UUID) -> None:
        model = _MODELS[kind]
        # Take a fresh READ COMMITTED snapshot after waiting for any FK writers.
        locked = await self.db.scalar(select(model.id).where(model.id == item_id).with_for_update())
        if locked is None:
            raise APIError(RESOURCE_NOT_FOUND, "资源不存在", 404)
        if not await self.eligible(kind, [item_id]):
            raise _conflict()
        link = _LINKS[kind]
        try:
            await self.db.execute(delete(link.class_).where(link == item_id))
            stmt = delete(model).where(model.id == item_id)
            if kind == "contests":
                # A concurrent edit to the arrangement may have delayed deletion.
                stmt = stmt.where(Contest.start_time > func.clock_timestamp())
            if await self.db.scalar(stmt.returning(model.id)) is None:
                raise _conflict()
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != "23503":
                raise
            raise _conflict() from exc
