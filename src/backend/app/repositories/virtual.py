from sqlalchemy import String, case, cast, exists, func, or_, select

from app.enums import ContestStatus, SubmissionStatus
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.contest import Contest, ContestProblem, VirtualParticipant, VirtualSession
from app.models.judge import Submission
from app.models.problem import Problem
from app.models.team import Team
from app.models.user import User
from app.repositories.contest import participant_history_visible
from app.repositories.contest_submission import ContestSubmissionRow
from app.repositories.submission import learning_history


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

    async def resumable(self, uid, cid, now):
        # Legacy memberships can contain multiple non-overlapping future sessions.
        # The earliest start prefers a running session, then the next scheduled one.
        return await self.db.scalar(
            self._mine(uid).where(
                VirtualSession.contest_id == cid, VirtualSession.finished_at.is_(None),
                VirtualSession.end_time > now,
            ).order_by(VirtualSession.start_time, VirtualSession.id).limit(1)
        )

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

    @staticmethod
    def _participant_count():
        return select(func.count()).select_from(VirtualParticipant).where(
            VirtualParticipant.session_id == VirtualSession.id
        ).correlate(VirtualSession).scalar_subquery()

    async def history(self, uid, page, size, keyword, *, site_admin: bool):
        query = self._mine(uid).add_columns(Contest.title, Contest.team_id, Contest.logo).join(
            Contest, Contest.id == VirtualSession.contest_id
        ).where(participant_history_visible(uid, site_admin=site_admin))
        if keyword:
            query = query.where(Contest.title.ilike(f"%{keyword}%"))
        total = await self.db.scalar(select(func.count()).select_from(query.subquery()))
        rows = await self.db.execute(
            query.add_columns(self._participant_count())
            .order_by(VirtualSession.start_time.desc(), VirtualSession.id)
            .limit(size).offset((page - 1) * size)
        )
        return rows.all(), total

    @staticmethod
    def _admin_rows():
        participants = VirtualRepository._participant_count()
        submissions = select(func.count()).select_from(Submission).where(
            Submission.virtual_session_id == VirtualSession.id
        ).correlate(VirtualSession).scalar_subquery()
        return (
            select(VirtualSession, Contest, Team.name, User.nickname, participants, submissions)
            .select_from(VirtualSession)
            .join(Contest, Contest.id == VirtualSession.contest_id)
            .join(User, User.id == VirtualSession.user_id)
            .outerjoin(Team, Team.id == Contest.team_id)
        )

    async def admin_sessions(self, page, page_size, keyword, status, contest_type, now):
        stmt = self._admin_rows()
        if keyword and keyword.strip():
            term = keyword.strip()
            stmt = stmt.where(or_(
                Contest.title.icontains(term, autoescape=True),
                Team.name.icontains(term, autoescape=True),
                cast(VirtualSession.id, String).istartswith(term, autoescape=True),
                exists(select(VirtualParticipant.user_id).join(
                    User, User.id == VirtualParticipant.user_id
                ).where(
                    VirtualParticipant.session_id == VirtualSession.id,
                    User.nickname.icontains(term, autoescape=True),
                ).correlate(VirtualSession)),
            ))
        if contest_type:
            stmt = stmt.where(Contest.contest_type == contest_type)
        if status == ContestStatus.FINISHED:
            stmt = stmt.where(or_(VirtualSession.finished_at.is_not(None), VirtualSession.end_time <= now))
        elif status:
            stmt = stmt.where(VirtualSession.finished_at.is_(None), VirtualSession.end_time > now,
                              VirtualSession.start_time > now if status == ContestStatus.SCHEDULED
                              else VirtualSession.start_time <= now)
        total = await self.db.scalar(stmt.with_only_columns(func.count(), maintain_column_froms=True))
        rows = await self.db.execute(stmt.order_by(VirtualSession.start_time.desc(), VirtualSession.id)
                                     .offset((page - 1) * page_size).limit(page_size))
        return rows.all(), total

    async def admin_session(self, sid):
        return (await self.db.execute(self._admin_rows().where(VirtualSession.id == sid))).first()

    async def admin_participants(self, sid):
        rows = await self.db.execute(
            select(VirtualParticipant.user_id, User.nickname, VirtualParticipant.joined_at)
            .join(User, User.id == VirtualParticipant.user_id)
            .where(VirtualParticipant.session_id == sid)
            .order_by(VirtualParticipant.joined_at, VirtualParticipant.user_id)
        )
        return rows.all()

    async def admin_records(self, sid, page, page_size, keyword, language, status, problem_id):
        stmt = (
            select(Submission.id, Submission.user_id, User.nickname, Submission.problem_id,
                   ContestProblem.letter, Problem.title.label("problem_title"), Submission.language,
                   Submission.status, Submission.score, Submission.time_used_ms, Submission.memory_used_kb,
                   Submission.created_at, Submission.contest_phase, Submission.rule_type)
            .select_from(Submission)
            .join(User, User.id == Submission.user_id)
            .join(Problem, Problem.id == Submission.problem_id)
            .outerjoin(ContestProblem, (ContestProblem.contest_id == Submission.contest_id)
                       & (ContestProblem.problem_id == Submission.problem_id))
            .where(Submission.virtual_session_id == sid)
        )
        if keyword and keyword.strip():
            stmt = stmt.where(User.nickname.icontains(keyword.strip(), autoescape=True))
        if language:
            stmt = stmt.where(Submission.language == language)
        if status:
            stmt = stmt.where(Submission.status == status)
        if problem_id:
            stmt = stmt.where(Submission.problem_id == problem_id)
        total = await self.db.scalar(stmt.with_only_columns(func.count(), maintain_column_froms=True))
        rows = await self.db.execute(stmt.order_by(Submission.created_at.desc(), Submission.id)
                                     .offset((page - 1) * page_size).limit(page_size))
        return rows.all(), total

    async def solved(self, uid, pids):
        return await self.db.scalar(select(func.count(Submission.problem_id.distinct())).where(
            *learning_history(uid), Submission.problem_id.in_(pids), Submission.status == SubmissionStatus.ACCEPTED,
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

    @staticmethod
    def _record_filters(sid, uid):
        # A session ID is always required; uid=None means the authorized room scope.
        filters = [Submission.virtual_session_id == sid]
        if uid is not None:
            filters.append(Submission.user_id == uid)
        return filters

    async def records(self, sid, *, uid):
        rows = await self.db.execute(select(
            Submission.id, Submission.user_id, User.nickname, Submission.problem_id,
            ContestProblem.letter, Problem.title.label("problem_title"), Submission.status,
            Submission.score, Submission.created_at, Submission.language, Submission.rule_type,
            Submission.time_used_ms, Submission.memory_used_kb, Submission.contest_phase,
        ).select_from(Submission)
          .join(User, User.id == Submission.user_id)
          .join(Problem, Problem.id == Submission.problem_id)
          .outerjoin(ContestProblem, (ContestProblem.contest_id == Submission.contest_id)
                     & (ContestProblem.problem_id == Submission.problem_id))
          .where(*self._record_filters(sid, uid))
          .order_by(Submission.created_at.desc(), Submission.id))
        return rows.all()

    async def detail(self, sid, record_id, *, uid):
        return await self.db.scalar(select(Submission).where(
            *self._record_filters(sid, uid), Submission.id == record_id,
        ))
