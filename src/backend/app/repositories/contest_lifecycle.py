"""比赛状态推进仓储：开赛 / 封榜 / 结束的时间条件批量更新。"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import ContestStatus
from app.models.contest import Contest


class ContestLifecycleRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def start_due_contests(self, now: datetime) -> None:
        """开赛：scheduled 且到达开始时间的比赛置为 running。"""
        await self.db.execute(
            update(Contest)
            .where(Contest.status == ContestStatus.SCHEDULED, Contest.start_time <= now)
            .values(status=ContestStatus.RUNNING)
        )

    async def list_freeze_candidates(self, now: datetime) -> list[Contest]:
        """封榜候选：running 且未冻结且已到封榜时间（freeze_time 非空且 <= now）。"""
        rows = await self.db.execute(
            select(Contest).where(
                Contest.status == ContestStatus.RUNNING,
                Contest.board_frozen == False,  # noqa: E712
                Contest.freeze_time.is_not(None),
                Contest.freeze_time <= now,
            )
        )
        return list(rows.scalars())

    async def freeze_contests(self, contest_ids: list[uuid.UUID], frozen_at: datetime) -> None:
        """批量置为已冻结（frozen_at 记录进入封榜时刻，滚榜揭晓序列的边界）。"""
        await self.db.execute(
            update(Contest)
            .where(Contest.id.in_(contest_ids))
            .values(board_frozen=True, frozen_at=frozen_at)
        )

    async def finish_due_contests(self, now: datetime) -> None:
        """结束：running 且到达结束时间的比赛置为 finished（解冻始终人工触发）。"""
        await self.db.execute(
            update(Contest)
            .where(Contest.status == ContestStatus.RUNNING, Contest.end_time <= now)
            .values(status=ContestStatus.FINISHED)
        )