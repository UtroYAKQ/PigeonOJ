from sqlalchemy import case, exists, func, select

from app.enums import SubmissionStatus
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contest import Contest, VirtualParticipant, VirtualSession
from app.models.judge import Submission
from app.models.team import TeamMember
from app.models.user import User
from app.repositories.contest_submission import ContestSubmissionRow


class VirtualRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def lock_user(self, uid):
        await self.db.scalar(select(User.id).where(User.id == uid).with_for_update())

    @staticmethod
    def _mine(uid):
        return select(VirtualSession).join(
            VirtualParticipant, VirtualParticipant.session_id == VirtualSession.id
        ).where(VirtualParticipant.user_id == uid)

    async def active(self, uid, cid, now):
        return await self.db.scalar(self._mine(uid).where(
            VirtualSession.contest_id == cid, VirtualSession.finished_at.is_(None),
            VirtualSession.start_time <= now, VirtualSession.end_time > now,
        ))

    async def overlaps(self, uid, start, end):
        return await self.db.scalar(self._mine(uid).where(
            VirtualSession.finished_at.is_(None),
            VirtualSession.start_time < end, VirtualSession.end_time > start,
        ).limit(1)) is not None

    async def session(self, cid, sid):
        return await self.db.scalar(select(VirtualSession).where(
            VirtualSession.id == sid, VirtualSession.contest_id == cid,
        ))

    async def joined(self, uid, sid):
        return await self.db.get(VirtualParticipant, (sid, uid)) is not None

    async def participants(self, sid):
        return list(await self.db.scalars(select(VirtualParticipant.user_id).where(
            VirtualParticipant.session_id == sid,
        )))

    async def enroll(self, session, uid, now):
        self.db.add(VirtualParticipant(session_id=session.id, user_id=uid, joined_at=now))
        await self.db.flush()

    async def create(self, session):
        self.db.add(session)
        await self.db.flush()
        await self.enroll(session, session.user_id, session.created_at)

    async def history(self, uid, page, size, keyword):
        teams = select(TeamMember.team_id).where(
            TeamMember.user_id == uid, TeamMember.status == "active"
        )
        query = self._mine(uid).add_columns(Contest.title, Contest.team_id, Contest.logo).join(
            Contest, Contest.id == VirtualSession.contest_id
        ).where(Contest.team_id.is_(None) | Contest.team_id.in_(teams))
        if keyword:
            query = query.where(Contest.title.ilike(f"%{keyword}%"))
        total = await self.db.scalar(select(func.count()).select_from(query.subquery()))
        rows = await self.db.execute(query.order_by(VirtualSession.start_time.desc())
                                     .limit(size).offset((page - 1) * size))
        return rows.all(), total

    async def solved(self, uid, pids):
        return await self.db.scalar(select(func.count(Submission.problem_id.distinct())).where(
            Submission.user_id == uid, Submission.problem_id.in_(pids), Submission.status == "accepted",
            Submission.submit_type != "verify", Submission.contest_phase.is_distinct_from("pre"),
        ))

    @staticmethod
    def _standing_filters(sid, uid, cutoff):
        # The frozen interval is private to the submitting user.
        filters = [Submission.virtual_session_id == sid]
        if cutoff is not None:
            filters.append((Submission.user_id == uid) | (Submission.created_at < cutoff))
        return filters

    async def problem_stats(self, sid, uid, cutoff):
        mine = Submission.user_id == uid
        accepted = Submission.status == SubmissionStatus.ACCEPTED
        rows = await self.db.execute(select(
            Submission.problem_id,
            func.count(),
            func.count(func.distinct(case((accepted, Submission.user_id)))),
            func.bool_or(mine),
            func.bool_or(mine & accepted),
        ).where(*self._standing_filters(sid, uid, cutoff)).group_by(Submission.problem_id))
        return {pid: (count, ac, solved if attempted else None)
                for pid, count, ac, attempted, solved in rows}

    async def has_pending(self, sid, uid):
        return bool(await self.db.scalar(select(exists().where(
            Submission.virtual_session_id == sid,
            Submission.user_id == uid,
            Submission.status.in_((SubmissionStatus.PENDING, SubmissionStatus.JUDGING)),
        ))))

    async def standings(self, sid, uid, cutoff):
        rows = await self.db.execute(select(
            Submission.id, Submission.user_id, Submission.problem_id, Submission.status,
            Submission.score, Submission.created_at,
        ).where(*self._standing_filters(sid, uid, cutoff)))
        return [ContestSubmissionRow(*row) for row in rows]

    async def records(self, uid, sid):
        rows = await self.db.execute(select(
            Submission.id, Submission.user_id, Submission.problem_id, Submission.status,
            Submission.score, Submission.created_at, Submission.language, Submission.rule_type,
            Submission.time_used_ms, Submission.memory_used_kb, Submission.contest_phase,
        ).where(Submission.user_id == uid, Submission.virtual_session_id == sid)
          .order_by(Submission.created_at.desc()))
        return rows.all()

    async def detail(self, uid, sid, record_id):
        return await self.db.scalar(select(Submission).where(
            Submission.user_id == uid, Submission.virtual_session_id == sid, Submission.id == record_id,
        ))
