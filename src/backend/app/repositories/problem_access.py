"""SQL adapter for personal-practice authorization (not submission attribution).

Keep predicates here, outside the bookmark and statistics use cases. SQL filtering
must agree with ProblemPolicy / ContestPolicy; it precedes pagination and counts.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import and_, false, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.access.filters import PracticeCandidate, PracticeEligibilityFilter
from app.enums import ContestType, ProblemStatus, ProblemVisibility, RegistrationStatus, RoleCode
from app.models.contest import Contest, ContestProblem, ContestRegistration
from app.models.problem import Problem
from app.models.team import Team, TeamProblemRef
from app.models.user import Role
from app.repositories.role import RoleRepository
from app.repositories.problem import team_org_problem


@dataclass(frozen=True)
class PracticePredicates:
    direct: ColumnElement[bool]
    eligible: ColumnElement[bool]


def practice_predicates(criteria: PracticeEligibilityFilter) -> PracticePredicates:
    """Current published problem authority: direct access OR valid team/contest distribution.

    One request time is supplied by the caller; the same predicate serves counts,
    search, candidate resolution and statistics. No unique source is selected.
    """
    visible = criteria.visibility
    published = Problem.status == ProblemStatus.PUBLISHED
    if visible.viewer_id is None:
        return PracticePredicates(false(), false())
    if visible.see_all:
        return PracticePredicates(true(), published)

    direct = or_(
        and_(
            Problem.org_id.is_(None),
            or_(Problem.visibility == ProblemVisibility.PUBLIC, Problem.owner_id == visible.viewer_id),
        ),
        Problem.org_id.in_(visible.org_ids),
    )
    # A CTE gives all three role checks the same relation instead of repeating
    # the four-table role join. Its data is local to this SQL statement.
    roles = RoleRepository.active_team_roles(visible.viewer_id).where(
        Role.code.in_([RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER])
    ).cte()
    referenced = (
        select(TeamProblemRef.id)
        .join(Team, Team.id == TeamProblemRef.team_id)
        .join(roles, roles.c.object_id == Team.id)
        .where(
            TeamProblemRef.problem_id == Problem.id,
            or_(Problem.org_id.is_(None), Team.org_id == Problem.org_id),
        )
        .correlate(Problem).exists()
    )
    # Same as ContestPolicy's ended VIEW_PROBLEMS decision with full access.
    # An invitation alone is insufficient. An organization problem also needs
    # a contest in the same active organization.
    registered = select(ContestRegistration.id).where(
        ContestRegistration.contest_id == Contest.id,
        ContestRegistration.user_id == visible.viewer_id,
        ContestRegistration.status == RegistrationStatus.REGISTERED,
    ).correlate(Contest).exists()
    contest_team_role = select(roles.c.object_id).where(
        roles.c.object_id == Contest.team_id,
    ).correlate(Contest).exists()
    contest_team_manager = select(roles.c.object_id).where(
        roles.c.object_id == Contest.team_id,
        roles.c.code.in_([RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN]),
    ).correlate(Contest).exists()
    public_contest = Contest.contest_type == ContestType.PUBLIC
    team_contest = Contest.contest_type == ContestType.TEAM
    contest_source = (
        select(ContestProblem.problem_id)
        .join(Contest, Contest.id == ContestProblem.contest_id)
        .where(
            ContestProblem.problem_id == Problem.id,
            or_(Problem.org_id.is_(None), and_(team_contest, team_org_problem(Contest.team_id, correlate=(Contest,)))),
            Contest.end_time <= criteria.now,
            or_(public_contest, and_(team_contest, contest_team_role)),
            or_(
                registered,
                and_(public_contest, Contest.owner_id == visible.viewer_id),
                and_(team_contest, contest_team_manager),
            ),
        )
        .correlate(Problem).exists()
    )
    return PracticePredicates(direct, and_(published, or_(direct, referenced, contest_source)))


class ProblemAccessRepository:
    """Access query adapter shared by personal practice and learning history."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def practice_candidates(
        self, criteria: PracticeEligibilityFilter, ids: set[UUID],
    ) -> list[PracticeCandidate]:
        if not ids:
            return []
        predicates = practice_predicates(criteria)
        rows = (
            await self.db.execute(
                select(Problem.id, Problem.org_id, predicates.direct.label("direct"))
                .where(Problem.id.in_(ids), predicates.eligible)
            )
        ).all()
        return [
            PracticeCandidate(problem_id=pid, org_id=org_id, direct=bool(direct))
            for pid, org_id, direct in rows
        ]
