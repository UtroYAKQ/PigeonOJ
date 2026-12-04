"""比赛榜单仓储。"""
from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.contest import (
    ContestBoardSnapshot,
    ContestRanking,
)
from app.models.user import User

class ContestRankingRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_row(
        self, contest_id: uuid.UUID, user_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ContestRanking | None:
        return await self.db.scalar(
            select(ContestRanking).where(
                ContestRanking.contest_id == contest_id,
                ContestRanking.user_id == user_id,
                ContestRanking.problem_id == problem_id,
            )
        )

    async def ensure_row(
        self, contest_id: uuid.UUID, user_id: uuid.UUID, problem_id: uuid.UUID, *, frozen: bool
    ) -> None:
        """原子补建榜单行（判题并发下 INSERT ON CONFLICT 幂等）。"""
        await self.db.execute(
            pg_insert(ContestRanking)
            .values(
                contest_id=contest_id,
                user_id=user_id,
                problem_id=problem_id,
                is_frozen=frozen,
            )
            .on_conflict_do_nothing(constraint="uq_contest_rankings_row")
        )

    async def increment_attempts(
        self, contest_id: uuid.UUID, user_id: uuid.UUID, problem_id: uuid.UUID
    ) -> int:
        """错误提交：attempts + 1（仅未通过且未冻结行生效，返回是否命中）。"""
        result = await self.db.execute(
            update(ContestRanking)
            .where(
                ContestRanking.contest_id == contest_id,
                ContestRanking.user_id == user_id,
                ContestRanking.problem_id == problem_id,
                ContestRanking.accepted == False,  # noqa: E712 - 条件更新契约原文
                ContestRanking.is_frozen == False,  # noqa: E712
            )
            .values(attempts=ContestRanking.attempts + 1, updated_at=func.now())
        )
        return result.rowcount or 0

    async def mark_accepted(
        self,
        contest_id: uuid.UUID,
        user_id: uuid.UUID,
        problem_id: uuid.UUID,
        *,
        accepted_at: datetime,
        penalty: int,
    ) -> int:
        """首次通过：幂等条件更新（仅 accepted=false 且未冻结行生效）。"""
        result = await self.db.execute(
            update(ContestRanking)
            .where(
                ContestRanking.contest_id == contest_id,
                ContestRanking.user_id == user_id,
                ContestRanking.problem_id == problem_id,
                ContestRanking.accepted == False,  # noqa: E712
                ContestRanking.is_frozen == False,  # noqa: E712
            )
            .values(accepted=True, accepted_at=accepted_at, penalty=penalty, updated_at=func.now())
        )
        return result.rowcount or 0

    async def bump_score(
        self, contest_id: uuid.UUID, user_id: uuid.UUID, problem_id: uuid.UUID, score: int
    ) -> int:
        """IOI：每题取历史最高分（仅未冻结行生效）。"""
        result = await self.db.execute(
            update(ContestRanking)
            .where(
                ContestRanking.contest_id == contest_id,
                ContestRanking.user_id == user_id,
                ContestRanking.problem_id == problem_id,
                ContestRanking.is_frozen == False,  # noqa: E712
            )
            .values(
                score=func.greatest(ContestRanking.score, score), updated_at=func.now()
            )
        )
        return result.rowcount or 0


    async def delete_rows(self, contest_id: uuid.UUID) -> None:
        await self.db.execute(delete(ContestRanking).where(ContestRanking.contest_id == contest_id))

    async def add_rows(self, rows: list[ContestRanking]) -> None:
        self.db.add_all(rows)
        await self.db.flush()

    async def list_rows_with_users(
        self, contest_id: uuid.UUID
    ) -> list[tuple[ContestRanking, User]]:
        rows = await self.db.execute(
            select(ContestRanking, User)
            .join(User, User.id == ContestRanking.user_id)
            .where(ContestRanking.contest_id == contest_id)
        )
        return [(row, user) for row, user in rows.all()]
    async def save_board_snapshot(
        self, contest_id: uuid.UUID, frozen_at: datetime, rows: list[dict]
    ) -> None:
        """封榜快照写入：替换旧快照，保持每场仅一份最新只读副本。"""
        await self.db.execute(
            delete(ContestBoardSnapshot).where(
                ContestBoardSnapshot.contest_id == contest_id
            )
        )
        self.db.add(
            ContestBoardSnapshot(contest_id=contest_id, frozen_at=frozen_at, rows=rows)
        )
        await self.db.flush()

    async def get_latest_board_snapshot(
        self, contest_id: uuid.UUID
    ) -> ContestBoardSnapshot | None:
        return await self.db.scalar(
            select(ContestBoardSnapshot)
            .where(ContestBoardSnapshot.contest_id == contest_id)
            .order_by(ContestBoardSnapshot.created_at.desc())
            .limit(1)
        )
