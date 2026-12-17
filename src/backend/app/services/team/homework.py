"""团队作业：复制题目与成员，作业成绩只聚合本次作业提交。"""
from uuid import UUID
from datetime import datetime

from sqlalchemy import func, select

from app.access import GATE_ORG, GATE_VISIBILITY
from app.access import SubmissionScope
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT
from app.enums import ProblemSetStatus, ProblemStatus, TeamStatus, SubmissionStatus, SubmissionContextType
from app.models.judge import Submission
from app.models.problem import Problem
from app.models.team import Homework, HomeworkMember, HomeworkProblem, Team
from app.models.user import User
from app.schemas.homework import HomeworkDetail, HomeworkItem, HomeworkProgress, HomeworkSummary
from app.schemas.judge import SubmissionCreate, SubmissionCreatedResponse
from app.services.problem import to_problem_detail
from app.services.team.scope import TeamScopedCases
from app.utils.datetime import utcnow

GATES = frozenset({GATE_VISIBILITY, GATE_ORG})


def _contains(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _submissions_scope(task: Homework, manager: bool, now: datetime) -> SubmissionScope:
    # _access guarantees this viewer is either a manager or an assigned member.
    return "all" if manager or now >= task.due_at else "own"


class HomeworkCases(TeamScopedCases):
    def __init__(self, db, *, teams, problems, submissions, set_repo, team_roles, self_test, dispatcher):
        super().__init__(db, team_roles=team_roles, self_test=self_test, dispatcher=dispatcher)
        self.teams = teams
        self.problems = problems
        self.submissions = submissions
        self.set_repo = set_repo

    async def _scope(self, user, team_id: UUID) -> bool:
        await self.require_member(user, team_id)
        team = await self.teams.get_team_or_404(team_id)
        if team.status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        if not await self.teams.is_active_member(team_id, user.id):
            raise APIError(RESOURCE_NOT_FOUND, "团队不存在", 404)
        return await self.is_manager(user, team_id)

    async def _access(self, user, team_id, homework_id):
        manager = await self._scope(user, team_id)
        task = await self.db.get(Homework, homework_id)
        if not task or task.team_id != team_id:
            raise APIError(RESOURCE_NOT_FOUND, "作业不存在", 404)
        member = await self.db.get(HomeworkMember, (task.id, user.id))
        if not member and not manager:
            raise APIError(RESOURCE_NOT_FOUND, "作业不存在", 404)
        return task, manager, member

    async def list_tasks(self, user, team_id, page, page_size, keyword=None):
        manager = await self._scope(user, team_id)
        stmt = select(Homework).where(Homework.team_id == team_id)
        if not manager:
            stmt = stmt.join(HomeworkMember).where(HomeworkMember.user_id == user.id)
        if keyword and keyword.strip():
            stmt = stmt.where(Homework.title.ilike(_contains(keyword.strip()), escape="\\"))
        total = await self.db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = await self.db.scalars(stmt.order_by(Homework.created_at.desc(), Homework.id)
                                     .offset((page - 1) * page_size).limit(page_size))
        return rows.all(), total

    async def create(self, user, team_id, body):
        await self.require_manager(user, team_id)
        await self._scope(user, team_id)
        source = await self.set_repo.get_by_id(body.set_id)
        if not source or source.team_id != team_id or source.status != ProblemSetStatus.ACTIVE:
            raise APIError(RESOURCE_NOT_FOUND, "团队题单不存在", 404)
        items = await self.set_repo.list_items_with_problem(source.id)
        if not items or any(problem.status != ProblemStatus.PUBLISHED for _, problem in items):
            raise APIError(RESOURCE_STATE_CONFLICT, "请选择非空且题目均已发布的题单", 400)
        now = utcnow()
        start = body.starts_at or now
        if body.due_at <= max(start, now):
            raise APIError(RESOURCE_STATE_CONFLICT, "截止时间必须晚于开始时间和当前时间", 400)
        ids = await self.teams.list_active_member_ids(team_id)
        task = Homework(team_id=team_id, creator_id=user.id, starts_at=start,
                        **body.model_dump(exclude={"starts_at"}))
        self.db.add(task)
        await self.db.flush()
        self.db.add_all(HomeworkProblem(homework_id=task.id, problem_id=p.id, position=i)
                        for i, (_, p) in enumerate(items))
        self.db.add_all(HomeworkMember(homework_id=task.id, user_id=uid) for uid in ids)
        await self.db.commit()
        return task

    async def detail(self, user, team_id, homework_id):
        task, manager, member = await self._access(user, team_id, homework_id)
        now = utcnow()
        problems = []
        if manager or now >= task.starts_at:
            rows = await self.db.execute(select(Problem.id, Problem.title).join(HomeworkProblem)
                .where(HomeworkProblem.homework_id == task.id).order_by(HomeworkProblem.position))
            problems = [HomeworkItem(id=pid, title=title) for pid, title in rows]
        names = {user.id: user.nickname}
        if manager:
            people = await self.teams.list_active_member_briefs(team_id)
            names = {person.user_id: person.nickname for person in people}
        roster = await self.db.scalars(select(HomeworkMember).where(
            HomeworkMember.homework_id == task.id, HomeworkMember.user_id.in_(names.keys())))
        progress = {m.user_id: HomeworkProgress(user_id=m.user_id, nickname=names[m.user_id])
                    for m in roster}
        rows = await self.db.execute(select(
            Submission.user_id, Submission.problem_id, func.max(Submission.score),
            func.bool_or(Submission.status == SubmissionStatus.ACCEPTED), func.bool_or(Submission.is_late)
        ).where(Submission.homework_id == task.id, Submission.user_id.in_(progress.keys()))
         .group_by(Submission.user_id, Submission.problem_id))
        for uid, pid, score, accepted, late in rows:
            row = progress[uid]
            row.scores[pid] = score
            row.late |= late
            if accepted:
                row.solved.add(pid)
        return HomeworkDetail(**HomeworkSummary.model_validate(task).model_dump(),
            problems=problems, members=sorted(progress.values(), key=lambda row: row.nickname),
            submissions_scope=_submissions_scope(task, manager, now), server_now=now,
            can_manage=manager, can_submit=bool(member and now >= task.starts_at
                                               and (now < task.due_at or task.allow_late)))

    async def _problem(self, user, team_id, homework_id, problem_id):
        task, manager, member = await self._access(user, team_id, homework_id)
        if (utcnow() < task.starts_at and not manager) or not await self.db.get(
            HomeworkProblem, (task.id, problem_id)
        ):
            raise APIError(RESOURCE_NOT_FOUND, "作业题目不存在", 404)
        return task, manager, member

    async def problem(self, user, team_id, homework_id, problem_id):
        task, manager, _ = await self._problem(user, team_id, homework_id, problem_id)
        detail = to_problem_detail(await self.problems.get_detail(problem_id, user, gates=GATES))
        if not manager and not task.show_editorial and utcnow() < task.due_at:
            detail.can_view_editorial = False
        return detail

    async def run(self, user, team_id, homework_id, problem_id, body):
        await self.problem(user, team_id, homework_id, problem_id)
        service = self._require_self_test()
        order = await service.create_order(user, problem_id, body, gates=GATES)
        return await service.run_once(order, user.id)

    async def submit(self, user, team_id, homework_id, problem_id, body):
        task, _, member = await self._problem(user, team_id, homework_id, problem_id)
        now = utcnow()
        late = now >= task.due_at
        if not member or now < task.starts_at or (late and not task.allow_late):
            raise APIError(RESOURCE_STATE_CONFLICT, "当前不可提交作业", 400)
        team = await self.db.get(Team, team_id)
        sub = await self.submissions.create(user, SubmissionCreate(
            problem_id=problem_id, language=body.language, code=body.code
        ), gates=GATES, homework_id=task.id, is_late=late, context_type=SubmissionContextType.TEAM,
            context_org_id=team.org_id, context_team_id=team_id)
        await self._require_dispatcher().dispatch(sub)
        return SubmissionCreatedResponse(submission_id=str(sub.id), status=sub.status)

    async def _student(self, user, team_id, homework_id, uid):
        _, manager, _ = await self._access(user, team_id, homework_id)
        if not manager and uid != user.id:
            await self.require_manager(user, team_id)
        member = await self.db.get(HomeworkMember, (homework_id, uid))
        if not member or not await self.teams.is_active_member(team_id, uid):
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        return member

    def _submission_query(self, homework_id):
        return (
            select(
                Submission.id, Submission.user_id, User.nickname, Submission.problem_id,
                Submission.status, Submission.score, Submission.time_used_ms,
                Submission.memory_used_kb, Submission.language, Submission.created_at,
                Submission.is_late,
            )
            .join(User, User.id == Submission.user_id)
            .where(Submission.homework_id == homework_id)
        )

    async def _page_submissions(self, stmt, page, page_size, *,
                                problem_id=None, language=None, status=None):
        if problem_id is not None:
            stmt = stmt.where(Submission.problem_id == problem_id)
        if language:
            stmt = stmt.where(Submission.language == language)
        if status:
            stmt = stmt.where(Submission.status == status)
        total = await self.db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = await self.db.execute(stmt.order_by(Submission.created_at.desc(), Submission.id)
                                     .offset((page - 1) * page_size).limit(page_size))
        return rows.all(), total

    async def attempts(self, user, team_id, homework_id, uid, page, page_size,
                       problem_id=None, language=None, status=None):
        await self._student(user, team_id, homework_id, uid)
        await self.submissions.validate_language_filter(language)
        stmt = self._submission_query(homework_id).where(Submission.user_id == uid)
        return await self._page_submissions(stmt, page, page_size, problem_id=problem_id,
                                            language=language, status=status)

    async def all_submissions(self, user, team_id, homework_id, page, page_size,
                              problem_id=None, language=None, status=None, keyword=None):
        task, manager, _ = await self._access(user, team_id, homework_id)
        if _submissions_scope(task, manager, utcnow()) != "all":
            await self.require_manager(user, team_id)
        await self.submissions.validate_language_filter(language)
        member_ids = await self.teams.list_active_member_ids(team_id)
        if not member_ids:
            return [], 0
        stmt = self._submission_query(homework_id).where(Submission.user_id.in_(member_ids))
        if keyword and keyword.strip():
            stmt = stmt.where(User.nickname.ilike(_contains(keyword.strip()), escape="\\"))
        return await self._page_submissions(stmt, page, page_size, problem_id=problem_id,
                                            language=language, status=status)

    async def submission(self, user, team_id, homework_id, sid):
        task, manager, _ = await self._access(user, team_id, homework_id)
        stmt = select(Submission.user_id).where(
            Submission.id == sid, Submission.homework_id == task.id
        ).join(HomeworkMember, (HomeworkMember.homework_id == task.id)
               & (HomeworkMember.user_id == Submission.user_id))
        if _submissions_scope(task, manager, utcnow()) == "own":
            stmt = stmt.where(Submission.user_id == user.id)
        uid = await self.db.scalar(stmt)
        if uid is None or not await self.teams.is_active_member(team_id, uid):
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        return await self.submissions.build_detail_by_id(sid)
