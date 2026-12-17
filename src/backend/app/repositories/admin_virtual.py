"""Read-only queries for platform moderation of virtual contest sessions."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import ContestStatus, ContestType
from app.models.contest import Contest, VirtualParticipant, VirtualSession
from app.models.judge import Submission
from app.models.team import Team
from app.models.user import User


class AdminVirtualRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    @staticmethod
    def _base(now: datetime):
        # Matches participant-facing status: start inclusive, end exclusive, legacy early finish wins.
        status = case(
            (
                VirtualSession.finished_at.is_not(None) | (VirtualSession.end_time <= now),
                ContestStatus.FINISHED.value,
            ),
            (VirtualSession.start_time > now, ContestStatus.SCHEDULED.value),
            else_=ContestStatus.RUNNING.value,
        )
        query = (
            select(
                VirtualSession.id,
                VirtualSession.contest_id,
                Contest.title.label("contest_title"),
                Contest.team_id,
                Team.name.label("team_name"),
                VirtualSession.user_id.label("creator_id"),
                User.nickname.label("creator_nickname"),
                VirtualSession.start_time,
                VirtualSession.end_time,
                status.label("status"),
            )
            .join(Contest, Contest.id == VirtualSession.contest_id)
            .join(User, User.id == VirtualSession.user_id)
            .outerjoin(Team, Team.id == Contest.team_id)
        )
        return query, status

    @staticmethod
    def _participant_count():
        return (
            select(func.count())
            .select_from(VirtualParticipant)
            .where(VirtualParticipant.session_id == VirtualSession.id)
            .correlate(VirtualSession)
            .scalar_subquery()
            .label("participant_count")
        )

    async def list_sessions(
        self,
        now: datetime,
        *,
        page: int,
        page_size: int,
        title: str,
        team: str,
        creator: str,
        source: ContestType | None,
        status: ContestStatus | None,
    ):
        query, session_status = self._base(now)
        if title:
            query = query.where(Contest.title.icontains(title, autoescape=True))
        if team:
            query = query.where(Team.name.icontains(team, autoescape=True))
        if creator:
            query = query.where(User.nickname.icontains(creator, autoescape=True))
        if source is not None:
            query = query.where(Contest.contest_type == source.value)
        if status is not None:
            query = query.where(session_status == status.value)
        total = await self.db.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
        if not total:
            return [], 0
        rows = await self.db.execute(
            query.add_columns(self._participant_count())
            .order_by(VirtualSession.start_time.desc(), VirtualSession.id.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
        return rows.mappings().all(), total

    async def get_session(self, session_id: UUID, now: datetime):
        query, _ = self._base(now)
        submission_count = (
            select(func.count())
            .select_from(Submission)
            .where(Submission.virtual_session_id == VirtualSession.id)
            .correlate(VirtualSession)
            .scalar_subquery()
            .label("submission_count")
        )
        row = await self.db.execute(
            query.add_columns(
                self._participant_count(),
                VirtualSession.created_at,
                VirtualSession.finished_at,
                submission_count,
            ).where(VirtualSession.id == session_id)
        )
        return row.mappings().one_or_none()
