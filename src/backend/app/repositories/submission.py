"""提交仓储：提交与测试点结果。"""
from __future__ import annotations
import uuid
from dataclasses import dataclass
from sqlalchemy import func, or_, select
from app.access.filters import ManagementSubmissionFilter
from app.models.contest import Contest
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from app.enums import ContestVisibility, SubmissionContextType, SubmissionStatus, SubmitType
from app.models.judge import Submission, SubmissionTestCaseResult
from app.schemas.judge import CaseResultRow
from app.models.org import Organization
from app.models.problem import Problem
from app.models.team import Homework, Team
from app.models.user import User


def _escape_like(value: str) -> str:
    """转义 LIKE / ILIKE 通配符（与 repositories/bookmark.py 同口径）。"""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass
class AdminSubmissionRow:
    """全站提交面板行：提交 + 提交人 + 提交来源（全站 / 团队 / 组织）。"""

    submission: Submission
    user: User
    problem_title: str | None
    problem_scope: str
    contest_title: str | None
    homework_title: str | None
    team_name: str | None
    org_name: str | None



def learning_history(user_id: uuid.UUID):
    """本人学习记录，排除验题与赛前测试。"""
    return (
        Submission.user_id == user_id,
        Submission.contest_phase.is_distinct_from("pre"),
        Submission.submit_type != SubmitType.VERIFY,
    )


def team_set_practice_scope(
    team_id: uuid.UUID, problem_ids: list[uuid.UUID], user_ids: list[uuid.UUID],
):
    """统一团队题单的提交列表、榜单和次数统计口径。"""
    return (
        Submission.problem_id.in_(problem_ids),
        Submission.user_id.in_(user_ids),
        Submission.context_type == SubmissionContextType.TEAM,
        Submission.context_team_id == team_id,
        Submission.submit_type == SubmitType.PRACTICE,
        Submission.contest_id.is_(None),
    )


class SubmissionRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, submission_id: uuid.UUID) -> Submission | None:
        return await self.db.get(Submission, submission_id)

    async def owned(self, submission_id: uuid.UUID, user_id: uuid.UUID) -> Submission | None:
        return await self.db.scalar(select(Submission).where(
            Submission.id == submission_id, Submission.user_id == user_id
        ))

    async def owned_status(self, submission_id: uuid.UUID, user_id: uuid.UUID) -> str | None:
        return await self.db.scalar(
            select(Submission.status).where(
                Submission.id == submission_id, Submission.user_id == user_id
            )
        )

    async def list_case_results(
        self, submission_id: uuid.UUID
    ) -> list[SubmissionTestCaseResult]:
        """提交的全部测试点结果行（详情展示用，按落库顺序）。"""
        return list(
            (
                await self.db.execute(
                    select(SubmissionTestCaseResult)
                    # 运行输出不展示；历史行可能数 MB，详情/轮询不读大字段
                    .options(defer(SubmissionTestCaseResult.output))
                    .where(SubmissionTestCaseResult.submission_id == submission_id)
                    .order_by(
                        SubmissionTestCaseResult.created_at,
                        SubmissionTestCaseResult.id,
                    )
                )
            ).scalars()
        )

    async def write_case_results(self, rows: list[CaseResultRow]) -> None:
        """批量写入逐测试点结果：PG INSERT ... ON CONFLICT DO UPDATE 单次往返。"""
        if not rows:
            return
        stmt = pg_insert(SubmissionTestCaseResult).values(
            [row.model_dump() for row in rows]
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_submission_case",
            set_={
                "status": stmt.excluded.status,
                "time_used_ms": stmt.excluded.time_used_ms,
                "memory_used_kb": stmt.excluded.memory_used_kb,
                "score": stmt.excluded.score,
                "output": stmt.excluded.output,
                "message": stmt.excluded.message,
            },
        )
        await self.db.execute(stmt)

    async def finish_submission(
        self,
        submission: Submission,
        *,
        status: str,
        score: int,
        time_used_ms: int | None,
        memory_used_kb: int | None,
        error_message: str | None = None,
    ) -> None:
        """提交收口：终态 / 分值 / 耗时 / 内存 / 错误信息统一写入口。"""
        submission.status = status
        submission.score = score
        submission.time_used_ms = time_used_ms
        submission.memory_used_kb = memory_used_kb
        submission.error_message = error_message
        await self.db.flush()

    async def create(self, submission: Submission) -> Submission:
        self.db.add(submission)
        await self.db.flush()
        return submission

    async def list_for_user(
        self, user_id: uuid.UUID, problem_id: uuid.UUID | None, status: str | None,
        page: int, page_size: int,
    ) -> tuple[list[Submission], int]:
        return await self._list_owner_page(
            list(learning_history(user_id)), problem_id, status, page, page_size
        )

    async def list_for_verification(
        self, user_id: uuid.UUID, problem_id: uuid.UUID, page: int, page_size: int,
    ) -> tuple[list[Submission], int]:
        return await self._list_owner_page(
            [Submission.user_id == user_id, Submission.submit_type == SubmitType.VERIFY],
            problem_id, None, page, page_size,
        )

    async def list_for_contest(
        self, user_id: uuid.UUID, contest_id: uuid.UUID, problem_id: uuid.UUID,
        page: int, page_size: int, *, include_pre: bool,
    ) -> tuple[list[Submission], int]:
        conditions = [
            Submission.user_id == user_id,
            Submission.contest_id == contest_id,
            Submission.submit_type == SubmitType.CONTEST,
            Submission.virtual_session_id.is_(None),
        ]
        if not include_pre:
            conditions.append(Submission.contest_phase.is_distinct_from("pre"))
        return await self._list_owner_page(conditions, problem_id, None, page, page_size)

    async def _list_owner_page(
        self, conditions: list, problem_id: uuid.UUID | None, status: str | None,
        page: int, page_size: int,
    ) -> tuple[list[Submission], int]:
        if problem_id:
            conditions.append(Submission.problem_id == problem_id)
        if status:
            conditions.append(Submission.status == status)
        total = (await self.db.scalar(select(func.count()).select_from(Submission).where(*conditions))) or 0
        rows = list(
            (
                await self.db.execute(
                    select(Submission)
                    # 列表摘要不读 code / error_message，避免大字段进入会话与响应装配
                    .options(defer(Submission.code), defer(Submission.error_message))
                    .where(*conditions)
                    .order_by(Submission.created_at.desc(), Submission.id.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, int(total)

    async def list_for_team_set(
        self,
        *,
        team_id: uuid.UUID,
        problem_ids: list[uuid.UUID],
        user_ids: list[uuid.UUID],
        status: SubmissionStatus | None,
        language: str | None,
        problem_id: uuid.UUID | None,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[tuple[Submission, User]], int]:
        """团队题单提交记录（团队成员 × 题单题目 × 练习提交）。

        口径与排行榜一致：排除验题（管理动作）与比赛提交（不属于题单练习）。
        keyword 模糊匹配提交人昵称；status / language / problem_id 精确过滤。
        """
        if not problem_ids or not user_ids:
            return [], 0
        conditions = list(team_set_practice_scope(team_id, problem_ids, user_ids))
        if problem_id:
            conditions.append(Submission.problem_id == problem_id)
        if status:
            conditions.append(Submission.status == status)
        if language:
            conditions.append(Submission.language == language)
        if keyword:
            conditions.append(
                User.nickname.ilike(f"%{_escape_like(keyword.strip())}%", escape="\\")
            )
        total = (
            await self.db.scalar(
                select(func.count())
                .select_from(Submission)
                .join(User, User.id == Submission.user_id)
                .where(*conditions)
            )
        ) or 0
        rows = (
            await self.db.execute(
                select(Submission, User)
                .options(defer(Submission.code), defer(Submission.error_message))
                .join(User, User.id == Submission.user_id)
                .where(*conditions)
                .order_by(Submission.created_at.desc(), Submission.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return [(submission, user) for submission, user in rows], int(total)

    async def team_member_problem_scores(
        self,
        *,
        team_id: uuid.UUID,
        problem_ids: list[uuid.UUID],
        user_ids: list[uuid.UUID],
    ) -> dict[tuple[uuid.UUID, uuid.UUID], int]:
        """团队题单排行榜：按（成员, 题目）返回最高分。

        口径与提交记录一致：排除验题与比赛提交，只统计当前在册成员。
        未提交的（成员, 题目）不在返回中（调用方补 None）。
        """
        if not problem_ids or not user_ids:
            return {}
        rows = (
            await self.db.execute(
                select(
                    Submission.user_id,
                    Submission.problem_id,
                    func.max(Submission.score).label("score"),
                )
                .where(*team_set_practice_scope(team_id, problem_ids, user_ids))
                .group_by(Submission.user_id, Submission.problem_id)
            )
        ).all()
        return {
            (user_id, problem_id): int(score or 0)
            for user_id, problem_id, score in rows
        }

    async def team_set_problem_counts(
        self,
        *,
        team_id: uuid.UUID,
        problem_ids: list[uuid.UUID],
        user_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, tuple[int, int]]:
        """按当前页题目聚合提交次数和 AC 次数（不按用户去重）。"""
        if not problem_ids or not user_ids:
            return {}
        rows = (
            await self.db.execute(
                select(
                    Submission.problem_id,
                    func.count(),
                    func.count().filter(Submission.status == SubmissionStatus.ACCEPTED),
                )
                .where(*team_set_practice_scope(team_id, problem_ids, user_ids))
                .group_by(Submission.problem_id)
            )
        ).all()
        return {problem_id: (int(total), int(accepted)) for problem_id, total, accepted in rows}

    @staticmethod
    def _problem_management_scope(access: ManagementSubmissionFilter):
        if access.include_restricted:
            return ()
        return (
            Submission.context_type != SubmissionContextType.PERSONAL,
            Submission.contest_phase.is_distinct_from("pre"),
            Submission.contest_phase.is_distinct_from("virtual"),
            Submission.virtual_session_id.is_(None),
            Submission.homework_id.is_(None),
            # 隐藏赛的记录统一在比赛上下文按场次授权；题目管理权不是读赛记录的凭据。
            or_(
                Submission.contest_id.is_(None),
                select(Contest.id).where(
                    Contest.id == Submission.contest_id,
                    Contest.visibility == ContestVisibility.LISTED,
                ).exists(),
            ),
        )

    async def get_problem_management_submission(
        self, problem_id: uuid.UUID, submission_id: uuid.UUID, *, access: ManagementSubmissionFilter,
    ) -> Submission | None:
        stmt = select(Submission).where(
            Submission.id == submission_id,
            Submission.problem_id == problem_id,
            *self._problem_management_scope(access),
        )
        if access.code_author_id is not None:
            stmt = stmt.where(Submission.user_id == access.code_author_id)
        return await self.db.scalar(stmt)

    async def list_for_problem(
        self, problem_id: uuid.UUID, status: str | None, keyword: str | None,
        language: str | None, submit_type: str | None, page: int, page_size: int, *, access: ManagementSubmissionFilter,
    ) -> tuple[list[tuple[Submission, User]], int]:
        """题目全员提交（join 用户，提交时间倒序分页；题目管理视角，权限由服务层校验）。

        keyword 模糊匹配提交人昵称；language / submit_type 精确匹配。
        """
        conditions = [Submission.problem_id == problem_id, *self._problem_management_scope(access)]
        if status:
            conditions.append(Submission.status == status)
        if keyword:
            conditions.append(
                User.nickname.ilike(f"%{_escape_like(keyword.strip())}%", escape="\\")
            )
        if language:
            conditions.append(Submission.language == language)
        if submit_type:
            conditions.append(Submission.submit_type == submit_type)
        # 显式 join：keyword 条件引用 User 列，避免 count 查询被隐式交叉连接放大
        total = (
            await self.db.scalar(
                select(func.count())
                .select_from(Submission)
                .join(User, User.id == Submission.user_id)
                .where(*conditions)
            )
        ) or 0
        rows = (
            await self.db.execute(
                select(Submission, User)
                .options(defer(Submission.code), defer(Submission.error_message))
                .join(User, User.id == Submission.user_id)
                .where(*conditions)
                .order_by(Submission.created_at.desc(), Submission.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return [(submission, user) for submission, user in rows], int(total)

    async def list_all_for_admin(
        self, *, submit_type: str | None, user_id: uuid.UUID | None,
        problem_id: uuid.UUID | None, status: str | None, language: str | None,
        submission_id: uuid.UUID | None = None, problem_prefix: str | None = None,
        submission_prefix: str | None = None, contest_title: str | None = None,
        source_name: str | None = None,
        problem_scope: str | None = None, keyword: str | None, page: int, page_size: int,
    ) -> tuple[list[AdminSubmissionRow], int]:
        """按提交来源、比赛和用户等条件过滤，分页与总数共用查询条件。"""
        conditions = []
        if submission_id:
            conditions.append(Submission.id == submission_id)
        # UUID 前八位对应连续区间，保留原列上的索引查询能力。
        for column, prefix in ((Submission.id, submission_prefix), (Submission.problem_id, problem_prefix)):
            if prefix:
                conditions.append(column.between(uuid.UUID(prefix + "0" * 24), uuid.UUID(prefix + "f" * 24)))
        if contest_title:
            conditions.append(Contest.title.icontains(contest_title.strip(), autoescape=True))
        if source_name:
            conditions.append(or_(
                Team.name.icontains(source_name.strip(), autoescape=True),
                Organization.name.icontains(source_name.strip(), autoescape=True),
            ))
        if submit_type:
            conditions.append(Submission.submit_type == submit_type)
        if user_id:
            conditions.append(Submission.user_id == user_id)
        if problem_id:
            conditions.append(Submission.problem_id == problem_id)
        if status:
            conditions.append(Submission.status == status)
        if language:
            conditions.append(Submission.language == language)
        if problem_scope:
            # 提交来源上下文（global / org / team），docs/contracts.md §10
            conditions.append(Submission.context_type == problem_scope)
        if keyword:
            conditions.append(
                User.nickname.ilike(f"%{_escape_like(keyword.strip())}%", escape="\\")
            )

        rows_stmt = (
            select(Submission, User, Problem.title, Contest.title, Homework.title, Team.name, Organization.name)
            .select_from(Submission)
            .join(User, User.id == Submission.user_id)
            .join(Problem, Problem.id == Submission.problem_id)
            .outerjoin(Homework, Homework.id == Submission.homework_id)
            .outerjoin(Contest, Contest.id == Submission.contest_id)
            .outerjoin(Team, Team.id == Submission.context_team_id)
            .outerjoin(Organization, Organization.id == Submission.context_org_id)
            .where(*conditions)
        )
        count_stmt = rows_stmt.with_only_columns(func.count())
        total = (await self.db.scalar(count_stmt)) or 0
        rows = (
            await self.db.execute(
                rows_stmt.options(defer(Submission.code), defer(Submission.error_message))
                .order_by(Submission.created_at.desc(), Submission.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return (
            [
                AdminSubmissionRow(
                    submission=submission,
                    user=user,
                    problem_title=title,
                    problem_scope=submission.context_type,
                    contest_title=contest_title,
                    homework_title=homework_title,
                    team_name=team_name,
                    org_name=org_name,
                )
                for (
                    submission, user, title, contest_title, homework_title,
                    team_name, org_name,
                ) in rows
            ],
            int(total),
        )
