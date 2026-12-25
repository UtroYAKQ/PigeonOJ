"""比赛榜单仓储。"""
from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.contest import (
    ContestBoardSnapshot,
    ContestRanking,
)


class ContestRankingRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def lock_live_cell(
        self, contest_id: uuid.UUID, user_id: uuid.UUID, problem_id: uuid.UUID, *,
        create: bool = True,
    ) -> ContestRanking | None:
        """创建或锁住单格直到事务结束；取得锁之后才能读取提交事实并重算。

        ON CONFLICT DO UPDATE 也锁住已存在的行。从同一语句取回最新 ORM
        对象，避免首次创建竞争或先读旧快照、后覆盖并发写入。
        """
        if not create:
            return await self.db.scalar(
                select(ContestRanking)
                .where(
                    ContestRanking.contest_id == contest_id,
                    ContestRanking.user_id == user_id,
                    ContestRanking.problem_id == problem_id,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        stmt = (
            pg_insert(ContestRanking)
            .values(contest_id=contest_id, user_id=user_id, problem_id=problem_id, is_frozen=False)
            .on_conflict_do_update(
                constraint="uq_contest_rankings_row", set_={"updated_at": func.now()}
            )
            .returning(ContestRanking)
            .execution_options(populate_existing=True)
        )
        return (await self.db.scalars(stmt)).one()

    async def delete_rows(self, contest_id: uuid.UUID) -> None:
        await self.db.execute(delete(ContestRanking).where(ContestRanking.contest_id == contest_id))

    async def add_rows(self, rows: list[ContestRanking]) -> None:
        self.db.add_all(rows)
        await self.db.flush()

    async def list_rows(self, contest_id: uuid.UUID) -> list[ContestRanking]:
        rows = await self.db.scalars(
            select(ContestRanking).where(ContestRanking.contest_id == contest_id)
        )
        return list(rows)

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
