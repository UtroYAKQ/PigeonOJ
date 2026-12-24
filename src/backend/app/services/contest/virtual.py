"""Scheduled virtual contests with shared timing and phase-scoped submission details."""
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from app.access import Action, Capability, ProblemPolicy, SubmissionScope, require_team_role
from app.core.exceptions import APIError, PARAM_FORMAT_INVALID, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT
from app.enums import (
    ContestStatus, RegistrationStatus, SubmissionContextType,
    SubmissionStatus,
)
from app.models.contest import VirtualSession
from app.schemas.contest import (
    AdminVirtualDetail, AdminVirtualParticipant, AdminVirtualSummary,
    BoardCell, BoardOut, BoardRow, ContestDetail, ContestProblemItemOut, ContestSubmissionItem,
    VirtualPreview, VirtualState, VirtualSummary,
)
from app.schemas.judge import SubmissionCreatedResponse
from app.services.contest.board import DEFAULT_PENALTY_FACTOR_MINUTES, _board_cache_key
from app.services.contest.scoring import _aggregate_final_rows, _row_key
from app.utils.datetime import utcnow

REPLAY_SECONDS = 30


def _status(session: VirtualSession, now: datetime) -> ContestStatus:
    # finished_at only exists on legacy attempts ended manually before migration 0073.
    if session.finished_at or now >= session.end_time:
        return ContestStatus.FINISHED
    return ContestStatus.SCHEDULED if now < session.start_time else ContestStatus.RUNNING


def _submission_scope(status: ContestStatus, joined: bool) -> SubmissionScope:
    if not joined or status == ContestStatus.SCHEDULED:
        return "denied"
    return "all" if status == ContestStatus.FINISHED else "own"


def _summary(session, title, team_id, now, *, logo):
    status = _status(session, now)
    return VirtualSummary(
        id=session.id, contest_id=session.contest_id, title=title, team_id=team_id, logo=logo,
        start_time=session.start_time, end_time=session.end_time, finished_at=session.finished_at,
        status=status, running=status == ContestStatus.RUNNING,
    )


def _check_running(session, now):
    if now < session.start_time:
        raise APIError(RESOURCE_STATE_CONFLICT, "虚拟比赛尚未开始", 409)
    if _status(session, now) == ContestStatus.FINISHED:
        raise APIError(RESOURCE_STATE_CONFLICT, "虚拟参赛已结束", 409)


def _problem_items(problems, submissions, uid):
    counts = Counter(s.problem_id for s in submissions)
    accepted = defaultdict(set)
    attempted = set()
    for sub in submissions:
        if sub.status == SubmissionStatus.ACCEPTED:
            accepted[sub.problem_id].add(sub.user_id)
        if sub.user_id == uid:
            attempted.add(sub.problem_id)
    return _items_from_stats(problems, {
        pid: (count, len(accepted[pid]), uid in accepted[pid] if pid in attempted else None)
        for pid, count in counts.items()
    })


def _items_from_stats(problems, stats):
    return [
        ContestProblemItemOut(
            problem_id=p.id, letter=cp.letter, title=p.title, score=cp.score, sort_order=cp.sort_order,
            solved=solved, submission_count=count, accepted_count=accepted,
        )
        for cp, p in problems
        for count, accepted, solved in (stats.get(p.id, (0, 0, None)),)
    ]


def _room_rows(contest, session, problems, submissions, members):
    rows, _ = _aggregate_final_rows(
        contest, submissions, problems, session.penalty_factor, {}, start_time=session.start_time,
    )
    # The formal scoring function only yields users with terminal results.
    scored = {row.user_id for row in rows}
    for uid in members:
        if uid not in scored:
            rows.append(BoardRow(
                user_id=uid, nickname="", rank=0, solved=0, total_penalty=0, total_score=0,
                cells=[BoardCell(problem_id=cp.problem_id, letter=cp.letter, problem_score=cp.score)
                       for cp, _ in problems],
            ))
    return rows


def _admin_summary(row, now):
    session, contest, team, creator, participants, submissions = row
    return AdminVirtualSummary(
        **_summary(session, contest.title, contest.team_id, now, logo=contest.logo).model_dump(),
        creator_id=session.user_id, creator_nickname=creator, team_name=team,
        rule_type=contest.rule_type, participant_count=participants, submission_count=submissions,
    )


class VirtualCases:
    async def admin_virtual_sessions(self, page, page_size, keyword, status, contest_type):
        now = utcnow()
        rows, total = await self.virtual.admin_sessions(page, page_size, keyword, status, contest_type, now)
        return [_admin_summary(row, now) for row in rows], total

    async def _admin_virtual_session(self, sid):
        row = await self.virtual.admin_session(sid)
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "虚拟参赛不存在", 404)
        return row

    async def admin_virtual_detail(self, sid) -> AdminVirtualDetail:
        row = await self._admin_virtual_session(sid)
        session, contest = row[:2]
        summary = _admin_summary(row, utcnow())
        participants = [AdminVirtualParticipant.model_validate(p)
                        for p in await self.virtual.admin_participants(sid)]
        names = {p.user_id: p.nickname for p in participants}
        problems = await self.repo.list_contest_problems(contest.id)
        # Only the current room, with no historical replay or freeze cutoff.
        submissions = await self.virtual.standings(sid, None, None)
        rows = _room_rows(contest, session, problems, submissions, names)
        rows.sort(key=lambda item: _row_key(contest.rule_type, item))
        for rank, item in enumerate(rows, 1):
            item.rank = rank
            item.nickname = names.get(item.user_id, "")
        return AdminVirtualDetail(
            **summary.model_dump(), participants=participants,
            problems=_problem_items(problems, submissions, None),
            board=BoardOut(contest_id=contest.id, rule_type=contest.rule_type, board_frozen=False, rows=rows),
        )

    async def admin_virtual_records(self, sid, page, page_size, keyword, language, status, problem_id):
        await self._admin_virtual_session(sid)
        rows, total = await self.virtual.admin_records(sid, page, page_size, keyword, language, status, problem_id)
        return [ContestSubmissionItem.model_validate(row) for row in rows], total

    async def virtual_history(self, user, page, size, keyword):
        rows, total = await self.virtual.history(
            user.id, page, size, keyword, site_admin=await self._is_site_admin(user),
        )
        now = utcnow()
        teams = await self.role_service.active_team_ids(user.id, {tid for _, _, tid, _ in rows if tid})
        items = []
        for session, title, team_id, logo in rows:
            locked = team_id is not None and team_id not in teams
            item = _summary(session, title, team_id, now, logo=None if locked else logo)
            item.locked = locked
            items.append(item)
        return items, total

    async def _virtual_context(self, user, cid, *, now=None):
        contest = await self._get_contest(cid)
        environment = await self._contest_environment(contest, user, now=now or utcnow())
        await self._contest_decision(user, contest, Action.VIEW, environment=environment)
        if contest.team_id:
            await require_team_role(await self._actor_for(user), contest.team_id)
        await self._contest_decision(user, contest, Action.SUBMIT, environment=environment)
        if environment.now < contest.end_time or contest.board_frozen:
            raise APIError(RESOURCE_STATE_CONFLICT, "比赛结束且解冻后可虚拟参赛", 409)
        decision = await self._ensure_problems_visible(contest, user, environment=environment)
        problems = await self.repo.list_contest_problems(cid, team_id=contest.team_id)
        full = decision.can(Capability.VIEW_ALL_PROBLEMS)
        if not problems or any(
            ProblemPolicy.distributed_gates(p, full_access=full) is None
            for _, p in problems
        ):
            raise APIError(RESOURCE_STATE_CONFLICT, "当前比赛无法完整参赛", 409)
        return contest, problems

    async def virtual_preview(self, user, cid):
        now = utcnow()
        _, problems = await self._virtual_context(user, cid, now=now)
        repo = self.virtual
        active = await repo.resumable(user.id, cid, now)
        return VirtualPreview(
            active=active.id if active else None,
            solved=await repo.solved(user.id, [p.id for _, p in problems]),
        )

    async def _check_overlap(self, uid, start, end):
        if await self.virtual.overlaps(uid, start, end):
            raise APIError(RESOURCE_STATE_CONFLICT, "与已参加的虚拟比赛时间重叠", 409)

    async def start_virtual(self, user, cid, start_time: datetime | None = None):
        contest, _ = await self._virtual_context(user, cid)
        # Serialize creation and joining across all rooms for this participant.
        await self.virtual.lock_user(user.id)
        now = utcnow()
        existing = await self.virtual.resumable(user.id, cid, now)
        if existing is not None:
            return _summary(existing, contest.title, contest.team_id, now, logo=contest.logo)
        try:
            start = start_time.astimezone(UTC) if start_time else now
            end = start + (contest.end_time - contest.start_time)
        except OverflowError as exc:
            raise APIError(PARAM_FORMAT_INVALID, "开始时间超出范围") from exc
        if start < now:
            raise APIError(PARAM_FORMAT_INVALID, "请选择未来的开始时间")
        await self._check_overlap(user.id, start, end)
        session = VirtualSession(
            user_id=user.id, contest_id=cid, start_time=start, end_time=end, created_at=now,
            penalty_factor=int(await self.config.get_value(
                "contest", "contest.penalty_factor_minutes", DEFAULT_PENALTY_FACTOR_MINUTES
            )),
        )
        await self.virtual.create(session)
        return _summary(session, contest.title, contest.team_id, now, logo=contest.logo)

    async def _session(self, cid, sid, *, participant=None):
        session = await self.virtual.session(cid, sid)
        if session is None or (participant and not await self.virtual.joined(participant, sid)):
            raise APIError(RESOURCE_NOT_FOUND, "虚拟参赛不存在", 404)
        return session

    async def join_virtual(self, user, cid, sid):
        contest, _ = await self._virtual_context(user, cid)
        session = await self._session(cid, sid)
        await self.virtual.lock_user(user.id)
        now = utcnow()
        if _status(session, now) == ContestStatus.FINISHED:
            raise APIError(RESOURCE_STATE_CONFLICT, "虚拟参赛已结束", 409)
        if not await self.virtual.joined(user.id, sid):
            await self._check_overlap(user.id, max(now, session.start_time), session.end_time)
            await self.virtual.enroll(session, user.id, now)
        return _summary(session, contest.title, contest.team_id, now, logo=contest.logo)

    async def virtual_problem(self, user, cid, sid, pid):
        session = await self._session(cid, sid, participant=user.id)
        now = utcnow()
        await self._virtual_context(user, cid, now=now)
        _check_running(session, now)
        detail = await self.get_problem_detail(user, cid, pid)
        return detail.model_copy(update=dict(tags=[], solution=None, can_view_editorial=False,
                                             can_manage=False, difficulty=None))

    async def virtual_run_problem_code(self, user, cid, sid, pid, body):
        session = await self._session(cid, sid, participant=user.id)
        now = utcnow()
        await self._virtual_context(user, cid, now=now)
        _check_running(session, now)
        return await self.run_problem_code(user, cid, pid, body)

    async def virtual_submit(self, user, cid, sid, pid, body):
        submitted_at = utcnow()
        contest, problems = await self._virtual_context(user, cid, now=submitted_at)
        if not any(p.id == pid for _, p in problems):
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        session = await self._session(cid, sid, participant=user.id)
        _check_running(session, submitted_at)
        submission = await self._require_submitter().create_contest_submission(
            user, contest_id=cid, virtual_session_id=sid, problem_id=pid,
            contest_phase="virtual", rule_type=contest.rule_type, submitted_at=submitted_at,
            code=body.code, language=body.language,
            context_type=SubmissionContextType.TEAM if contest.team_id else SubmissionContextType.GLOBAL,
            context_team_id=contest.team_id,
        )
        await self._require_dispatcher().dispatch(submission)
        return SubmissionCreatedResponse(submission_id=str(submission.id), status=submission.status)

    async def virtual_result(self, user, cid, sid, record_id):
        now = utcnow()
        session = await self._session(cid, sid, participant=user.id)
        await self._virtual_context(user, cid, now=now)
        scope = _submission_scope(_status(session, now), True)
        if scope == "denied":
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        record = await self.virtual.detail(sid, record_id, uid=user.id if scope == "own" else None)
        if not record:
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        return await self._require_submission_detail().build_detail(record)

    async def _replay(self, contest, elapsed):
        # Cache only public rows. Personal results and nicknames are added after lookup.
        boundary = contest.freeze_time
        frozen = bool(boundary and contest.start_time + elapsed >= boundary)
        seconds = int(elapsed.total_seconds()) // REPLAY_SECONDS * REPLAY_SECONDS
        cutoff = boundary if frozen else contest.start_time + timedelta(seconds=seconds)
        mode = f"replay:{cutoff.timestamp()}"
        board = await self._load_board_cache(_board_cache_key(contest.id, mode))
        if board is None:
            board = BoardOut(contest_id=contest.id, rule_type=contest.rule_type,
                             board_frozen=frozen, rows=await self._snapshot_rows(contest, cutoff))
            await self._store_board_cache(contest, board, mode=mode, ttl=REPLAY_SECONDS * 2)
        return board

    async def virtual_state(
        self, user, cid, sid, board_mode="auto", *, include_records=True, include_board=True,
    ):
        now = utcnow()
        contest, problems = await self._virtual_context(user, cid, now=now)
        session = await self._session(cid, sid)
        members = set(await self.virtual.participants(sid))
        joined = user.id in members
        summary = _summary(session, contest.title, contest.team_id, now, logo=contest.logo)
        freeze_time = (session.start_time + (contest.freeze_time - contest.start_time)
                       if contest.freeze_time else None)
        frozen = bool(summary.running and freeze_time and now >= freeze_time)
        scope = _submission_scope(summary.status, joined)
        visible = scope != "denied"
        detail = ContestDetail(
            id=cid, title=contest.title, description=contest.description, logo=contest.logo,
            contest_type=contest.contest_type, visibility=contest.visibility,
            rule_type=contest.rule_type, status=summary.status,
            start_time=session.start_time, end_time=session.finished_at or session.end_time,
            register_start_time=session.created_at, register_end_time=session.finished_at or session.end_time,
            freeze_time=freeze_time, board_frozen=frozen, registered_count=len(members),
            problem_count=len(problems), created_at=session.created_at, updated_at=session.created_at,
            my_registration=RegistrationStatus.REGISTERED if joined else None,
            can_register=not joined and summary.status != ContestStatus.FINISHED,
            can_submit=joined and summary.running, can_view_problems=visible,
            submissions_scope=scope, server_now=now,
        )
        if board_mode == "auto":
            board_mode = "room" if len(members) > 1 else "history"
        state = VirtualState(
            session=summary, detail=detail, joined=joined, now=now, frozen=frozen, board_mode=board_mode,
        )
        # Reading an invitation never enrols the visitor or discloses any attempt data.
        if not visible:
            return state

        cutoff = freeze_time if frozen else None
        if include_board:
            submissions = await self.virtual.standings(sid, user.id, cutoff)
            detail.problems = _problem_items(problems, submissions, user.id)
        else:
            stats = await self.virtual.problem_stats(sid, user.id, cutoff)
            detail.problems = _items_from_stats(problems, stats)

        if include_records:
            state.records = [
                ContestSubmissionItem.model_validate(record)
                for record in await self.virtual.records(sid, uid=user.id if scope == "own" else None)
            ]
            state.pending = any(
                record.user_id == user.id and record.status in (SubmissionStatus.PENDING, SubmissionStatus.JUDGING)
                for record in state.records
            )
        else:
            state.pending = await self.virtual.has_pending(sid, user.id)

        if not include_board:
            return state
        rows = _room_rows(contest, session, problems, submissions, members)
        if board_mode == "history":
            original = (await self._replay(contest, now - session.start_time) if summary.running
                        else await self._live_board(contest))
            # Compare first solves on the same time axis. Do not change cached formal rows.
            shift = session.start_time - contest.start_time
            for row in original.rows:
                if row.user_id in members:
                    continue
                aligned = row.model_copy(deep=True)
                for cell in aligned.cells:
                    if cell.accepted_at:
                        cell.accepted_at += shift
                rows.append(aligned)
        nicknames = await self.submissions.list_user_nicknames([row.user_id for row in rows])
        rows.sort(key=lambda row: _row_key(contest.rule_type, row))
        for index, row in enumerate(rows, 1):
            row.rank = index
            row.nickname = nicknames.get(row.user_id, "")
            if row.user_id == user.id:
                state.me = row
        state.rows = rows
        return state
