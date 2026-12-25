"""比赛提交查询仓储。"""
from __future__ import annotations
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from app.enums import (
    SubmissionStatus,
    SubmitType,
)
from app.models.judge import Submission
from app.models.user import User


@dataclass(frozen=True)
class ContestSubmissionRow:
    """榜单聚合所需的最小提交投影（避免把 code 等大字段载入内存）。"""

    id: uuid.UUID
    user_id: uuid.UUID
    problem_id: uuid.UUID
    status: str
    score: int
    created_at: datetime


class ContestSubmissionQueryRepository:
    """比赛提交查询（榜单重算的权威数据源）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_user_nicknames(self, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        """批量取用户当前昵称：榜单展示字段不随缓存固化，改昵称即时生效。"""
        if not user_ids:
            return {}
        rows = await self.db.execute(
            select(User.id, User.nickname).where(User.id.in_(user_ids))
        )
        return dict(rows.all())

    async def list_team_nicknames(self, contest_id: uuid.UUID) -> dict[uuid.UUID, str]:
        """该比赛出现过提交的用户昵称映射（滚榜/榜单装配用，单查询无 N+1）。"""
        rows = await self.db.execute(
            select(Submission.user_id, User.nickname)
            .join(User, User.id == Submission.user_id)
            .where(
                Submission.contest_id == contest_id,
                Submission.submit_type == SubmitType.CONTEST,
                Submission.contest_phase == "official",
            )
            .distinct()
        )
        return dict(rows.all())

    async def list_contest_submissions(
        self, contest_id: uuid.UUID, *, before: datetime | None = None,
        cell: tuple[uuid.UUID, uuid.UUID] | None = None,
    ) -> list[ContestSubmissionRow]:
        """比赛内正式提交的最小投影（不含赛后补题），按提交时间正序。

        榜单聚合只用 id/user_id/problem_id/status/score/created_at；不加载 code，
        避免 1 万提交时 TOAST 大字段占满会话与进程内存。
        """
        stmt = select(
            Submission.id, Submission.user_id, Submission.problem_id,
            Submission.status, Submission.score, Submission.created_at,
        ).where(
            Submission.contest_id == contest_id,
            Submission.submit_type == SubmitType.CONTEST,
            Submission.contest_phase == "official",
        )
        if before is not None:
            stmt = stmt.where(Submission.created_at < before)
        if cell is not None:
            user_id, problem_id = cell
            stmt = stmt.where(Submission.user_id == user_id, Submission.problem_id == problem_id)
        rows = (await self.db.execute(stmt.order_by(Submission.created_at, Submission.id))).all()
        return [ContestSubmissionRow(*row) for row in rows]

    async def list_records_with_users(
        self, contest_id: uuid.UUID, *, page: int, page_size: int,
        include_pre: bool = False, own_user_id: uuid.UUID | None = None,
        keyword: str | None = None, language: str | None = None,
        status: str | None = None, problem_id: uuid.UUID | None = None,
    ) -> tuple[list[tuple[Submission, User]], int]:
        """比赛提交记录（join 用户，提交时间倒序分页）。

        keyword 模糊匹配提交人昵称；language / status / problem_id 精确过滤。
        """
        conditions = [
            Submission.virtual_session_id.is_(None),
            Submission.contest_id == contest_id,
            Submission.submit_type == SubmitType.CONTEST,
        ]
        if not include_pre:
            conditions.append(Submission.contest_phase.is_distinct_from("pre"))
        if own_user_id is not None:
            conditions.append(Submission.user_id == own_user_id)
        if keyword:
            conditions.append(User.nickname.ilike(f"%{keyword}%"))
        if language:
            conditions.append(Submission.language == language)
        if status:
            conditions.append(Submission.status == status)
        if problem_id:
            conditions.append(Submission.problem_id == problem_id)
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
                .options(defer(Submission.code))
                .join(User, User.id == Submission.user_id)
                .where(*conditions)
                .order_by(Submission.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return [(submission, user) for submission, user in rows], int(total)

    async def get_contest_submission(
        self, contest_id: uuid.UUID, submission_id: uuid.UUID, *,
        include_pre: bool = True, own_user_id: uuid.UUID | None = None,
    ) -> Submission | None:
        """按比赛归属及授权范围读取单条提交。"""
        conditions = [
            Submission.id == submission_id,
            Submission.virtual_session_id.is_(None),
            Submission.contest_id == contest_id,
            Submission.submit_type == SubmitType.CONTEST,
        ]
        if not include_pre:
            conditions.append(Submission.contest_phase.is_distinct_from("pre"))
        if own_user_id is not None:
            conditions.append(Submission.user_id == own_user_id)
        return await self.db.scalar(select(Submission).where(*conditions))

    async def list_accepted_submissions(
        self, contest_id: uuid.UUID, user_id: uuid.UUID, problem_id: uuid.UUID
    ) -> list[Submission]:
        """榜单单格成功提交：该 (选手, 题目) 在比赛内的 AC 提交（不含赛后补题），时间正序。"""
        return list(
            (
                await self.db.execute(
                    select(Submission)
                    .options(defer(Submission.code))
                    .where(
                        Submission.contest_id == contest_id,
                        Submission.user_id == user_id,
                        Submission.problem_id == problem_id,
                        Submission.submit_type == SubmitType.CONTEST,
                        Submission.status == SubmissionStatus.ACCEPTED,
                        Submission.contest_phase == "official",
                    )
                    .order_by(Submission.created_at)
                )
            ).scalars()
        )
