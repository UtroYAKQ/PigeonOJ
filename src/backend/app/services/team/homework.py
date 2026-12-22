"""团队作业：复制题目与成员，作业成绩只聚合本次作业提交。"""
from uuid import UUID
from datetime import datetime

from sqlalchemy import func, select

from app.access import SubmissionScope, require_org_role
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT
from app.enums import (
    ProblemSetStatus, ProblemStatus, ProblemVisibility, RoleLevel, SubmissionContextType, TeamStatus,
)
from app.models.judge import Submission
from app.models.problem import Problem
from app.models.team import Homework, HomeworkMember, HomeworkProblem, Team
from app.models.user import User
from app.schemas.homework import (
    AdminHomeworkDetail,
    AdminHomeworkProblem,
    AdminHomeworkRow,
    AdminHomeworkUpdate,
    HomeworkAdminSummary,
    HomeworkDetail,
    HomeworkItem,
    HomeworkProgress,
    HomeworkStanding,
    HomeworkSummary,
)
from app.schemas.judge import SubmissionCreate, SubmissionCreatedResponse
from app.services.problem import to_problem_detail
from app.services.team.scope import TeamScopedCases
from app.utils.datetime import utcnow



def _contains(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _submissions_scope(task: Homework, manager: bool, now: datetime) -> SubmissionScope:
    # _access guarantees this viewer is either a manager or an assigned member.
    return "all" if manager or now >= task.due_at else "own"


class HomeworkCases(TeamScopedCases):
    def __init__(self, db, *, teams, problems, submissions, set_repo, problem_repo, homework_repo,
                 team_roles, org_roles, self_test, dispatcher):
        super().__init__(db, team_roles=team_roles, org_roles=org_roles,
                         self_test=self_test, dispatcher=dispatcher)
        self.problem_repo = problem_repo
        self.homework_repo = homework_repo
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

    async def count_team_homeworks(self, team_ids: list[UUID]) -> dict[UUID, int]:
        """批量统计各团队作业数（团队空间管理端展示用）。"""
        return await self.teams.count_team_homeworks(team_ids)

    async def admin_list_tasks(self, team_id: UUID, *, keyword: str | None,
                               page: int, page_size: int) -> tuple[list[HomeworkAdminSummary], int]:
        """团队作业管理视图（admin 全量，免成员门与团队状态门）。"""
        stmt = select(Homework).where(Homework.team_id == team_id)
        if keyword and keyword.strip():
            stmt = stmt.where(Homework.title.ilike(_contains(keyword.strip()), escape="\\"))
        total = await self.db.scalar(select(func.count()).select_from(stmt.subquery()))
        rows = (await self.db.scalars(
            stmt.order_by(Homework.created_at.desc(), Homework.id)
            .offset((page - 1) * page_size).limit(page_size)
        )).all()
        ids = [row.id for row in rows]
        problem_counts: dict[UUID, int] = {}
        member_counts: dict[UUID, int] = {}
        if ids:
            problem_rows = await self.db.execute(
                select(HomeworkProblem.homework_id, func.count())
                .where(HomeworkProblem.homework_id.in_(ids))
                .group_by(HomeworkProblem.homework_id)
            )
            problem_counts = {homework_id: int(count) for homework_id, count in problem_rows.all()}
            active_ids = await self.teams.list_active_member_ids(team_id)
            if active_ids:
                member_rows = await self.db.execute(
                    select(HomeworkMember.homework_id, func.count())
                    .where(HomeworkMember.homework_id.in_(ids),
                           HomeworkMember.user_id.in_(active_ids))
                    .group_by(HomeworkMember.homework_id)
                )
                member_counts = {homework_id: int(count) for homework_id, count in member_rows.all()}
        items = []
        for row in rows:
            data = HomeworkSummary.model_validate(row)
            items.append(HomeworkAdminSummary(
                **data.model_dump(),
                problem_count=problem_counts.get(row.id, 0),
                member_count=member_counts.get(row.id, 0),
            ))
        return items, int(total or 0)

    async def admin_page(self, *, page, page_size, keyword, status, allow_late):
        rows, total = await self.homework_repo.admin_page(
            page=page, page_size=page_size, keyword=keyword, status=status, allow_late=allow_late, now=utcnow()
        )
        return [AdminHomeworkRow.model_validate(row) for row in rows], total

    async def admin_detail(self, homework_id: UUID) -> AdminHomeworkDetail:
        row = await self.homework_repo.admin_detail(homework_id)
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "作业不存在", 404)
        problems = await self.homework_repo.admin_problems(homework_id)
        return AdminHomeworkDetail(
            **AdminHomeworkRow.model_validate(row).model_dump(), instructions=row.instructions,
            problems=[AdminHomeworkProblem(id=pid, title=title, org_id=org) for pid, title, org in problems],
        )

    async def admin_members(self, homework_id: UUID, page, page_size, keyword):
        task = await self.db.get(Homework, homework_id)
        if task is None:
            raise APIError(RESOURCE_NOT_FOUND, "作业不存在", 404)
        return await self._standings(task, page, page_size, keyword)

    async def admin_update(self, homework_id: UUID, body: AdminHomeworkUpdate) -> None:
        row = await self.homework_repo.for_update(homework_id)
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "作业不存在", 404)
        task, team_status = row
        if team_status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        now = utcnow()
        start, due = body.starts_at or task.starts_at, body.due_at or task.due_at
        if start != task.starts_at:
            if task.starts_at <= now:
                raise APIError(RESOURCE_STATE_CONFLICT, "作业开始后不能修改开始时间", 409)
            if start <= now:
                raise APIError(RESOURCE_STATE_CONFLICT, "新的开始时间须晚于当前时间", 400)
        if due <= start or (due != task.due_at and due <= now):
            raise APIError(RESOURCE_STATE_CONFLICT, "截止时间必须晚于开始时间和当前时间", 400)
        for key, value in body.model_dump(exclude_unset=True).items():
            setattr(task, key, value)

    async def _problem_ids(self, user, team_id, body) -> list[UUID]:
        if body.problem_ids is not None:
            found = await self.problem_repo.list_team_arrangeable(team_id, user.id, body.problem_ids)
            if len(found) != len(body.problem_ids):
                raise APIError(RESOURCE_STATE_CONFLICT, "作业包含未发布或不可用的题目", 400)
            return body.problem_ids

        team = await self.teams.get_team_or_404(team_id)
        if team.org_id is None:
            raise APIError(RESOURCE_NOT_FOUND, "题单不存在", 404)
        await require_org_role(await self._actor_for(user), team.org_id, level=RoleLevel.ADMIN)
        source = await self.set_repo.get_by_id(body.org_set_id)
        if not source or source.org_id != team.org_id or source.status != ProblemSetStatus.ACTIVE:
            raise APIError(RESOURCE_NOT_FOUND, "题单不存在", 404)
        items = await self.set_repo.list_items_with_problem(source.id)
        if not items or any(
            p.status != ProblemStatus.PUBLISHED or not (
                p.org_id == team.org_id or (p.org_id is None and p.visibility == ProblemVisibility.PUBLIC)
            ) for _, p in items
        ):
            raise APIError(RESOURCE_STATE_CONFLICT, "请选择非空且题目均可用的组织题单", 400)
        return [p.id for _, p in items]

    async def create(self, user, team_id, body):
        await self.require_manager(user, team_id)
        await self._scope(user, team_id)
        problem_ids = await self._problem_ids(user, team_id, body)
        now = utcnow()
        start = body.starts_at or now
        if body.due_at <= max(start, now):
            raise APIError(RESOURCE_STATE_CONFLICT, "截止时间必须晚于开始时间和当前时间", 400)
        ids = await self.teams.list_active_member_ids(team_id)
        task = Homework(team_id=team_id, creator_id=user.id, starts_at=start, set_id=body.org_set_id,
                        **body.model_dump(exclude={"starts_at", "org_set_id", "problem_ids"}))
        self.db.add(task)
        await self.db.flush()
        self.db.add_all(HomeworkProblem(homework_id=task.id, problem_id=pid, position=i)
                        for i, pid in enumerate(problem_ids))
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
        mine = [HomeworkProgress(user_id=user.id, nickname=user.nickname)] if member else []
        await self._fill_scores(task.id, mine)
        return HomeworkDetail(**HomeworkSummary.model_validate(task).model_dump(),
            problems=problems, members=mine,
            member_count=await self.homework_repo.member_count(team_id, task.id) if manager else None,
            submissions_scope=_submissions_scope(task, manager, now), server_now=now,
            can_manage=manager, can_submit=bool(member and now >= task.starts_at
                                               and (now < task.due_at or task.allow_late)))

    async def members(self, user, team_id, homework_id, page, page_size, keyword):
        await self.require_manager(user, team_id)
        task, _, _ = await self._access(user, team_id, homework_id)
        return await self._standings(task, page, page_size, keyword)

    async def _standings(self, task: Homework, page, page_size, keyword):
        rows, total = await self.homework_repo.member_page(task.team_id, task.id, page, page_size, keyword)
        standings = [HomeworkStanding(user_id=uid, nickname=name, rank=rank) for uid, name, rank in rows]
        await self._fill_scores(task.id, standings)
        return standings, total

    async def _fill_scores(self, homework_id: UUID, members: list[HomeworkProgress]) -> None:
        progress = {row.user_id: row for row in members}
        for uid, pid, score, accepted, late in await self.homework_repo.scores(homework_id, list(progress)):
            row = progress[uid]
            row.scores[pid] = score
            row.late |= late
            if accepted:
                row.solved.add(pid)

    async def _problem(self, user, team_id, homework_id, problem_id):
        task, manager, member = await self._access(user, team_id, homework_id)
        if (utcnow() < task.starts_at and not manager) or not await self.db.get(
            HomeworkProblem, (task.id, problem_id)
        ):
            raise APIError(RESOURCE_NOT_FOUND, "作业题目不存在", 404)
        return task, manager, member, await self.distributed_problem_gates(team_id, problem_id)

    async def problem(self, user, team_id, homework_id, problem_id):
        task, manager, _, gates = await self._problem(user, team_id, homework_id, problem_id)
        detail = to_problem_detail(await self.problems.get_detail(problem_id, user, gates=gates))
        if not manager and not task.show_editorial and utcnow() < task.due_at:
            detail.can_view_editorial = False
        return detail

    async def run(self, user, team_id, homework_id, problem_id, body):
        _, _, _, gates = await self._problem(user, team_id, homework_id, problem_id)
        service = self._require_self_test()
        order = await service.create_order(user, problem_id, body, gates=gates)
        return await service.run_once(order, user.id)

    async def submit(self, user, team_id, homework_id, problem_id, body):
        task, _, member, gates = await self._problem(user, team_id, homework_id, problem_id)
        now = utcnow()
        late = now >= task.due_at
        if not member or now < task.starts_at or (late and not task.allow_late):
            raise APIError(RESOURCE_STATE_CONFLICT, "当前不可提交作业", 400)
        team = await self.db.get(Team, team_id)
        sub = await self.submissions.create(user, SubmissionCreate(
            problem_id=problem_id, language=body.language, code=body.code
        ), gates=gates, homework_id=task.id, is_late=late, context_type=SubmissionContextType.TEAM,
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
