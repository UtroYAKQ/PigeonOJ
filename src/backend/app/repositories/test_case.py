"""测试点仓储。"""
from __future__ import annotations
import uuid
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.problem import TestCase

class TestCaseRepository:
    """测试点数据访问。

    行不可变版本化：集合成员资格由 problems.active_case_ids / pending_case_ids
    引用列表定义，
    行永不物理删除，被取代的旧行自然退役留档。
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, test_case_id: uuid.UUID) -> TestCase | None:
        return await self.db.get(TestCase, test_case_id)

    async def list_by_problem(self, problem_id: uuid.UUID) -> list[TestCase]:
        """题目全部版本行（含已退役），按判题顺序。"""
        return list(
            (
                await self.db.execute(
                    select(TestCase)
                    .where(TestCase.problem_id == problem_id)
                    .order_by(TestCase.sort_order, TestCase.created_at)
                )
            ).scalars()
        )

    async def list_by_problem_ids(self, problem_ids: list[uuid.UUID]) -> list[TestCase]:
        """多个题目的全部测试点行（题库导出批量装配用）。"""
        if not problem_ids:
            return []
        return list(
            (
                await self.db.execute(
                    select(TestCase).where(TestCase.problem_id.in_(problem_ids))
                )
            ).scalars()
        )

    async def list_by_ids(
        self, problem_id: uuid.UUID, case_ids: list[uuid.UUID],
    ) -> list[TestCase]:
        """按给定 id 顺序返回集合行（限定 problem 防越界；未知 id 忽略）。"""
        if not case_ids:
            return []
        rows = {
            row.id: row
            for row in (
                await self.db.execute(
                    select(TestCase).where(TestCase.problem_id == problem_id, TestCase.id.in_(case_ids))
                )
            ).scalars()
        }
        return [rows[cid] for cid in case_ids if cid in rows]

    async def add_test_cases(self, rows: list[TestCase]) -> None:
        self.db.add_all(rows)
        await self.db.flush()

    async def add_test_case(self, row: TestCase) -> None:
        self.db.add(row)
        await self.db.flush()

    async def get_names(self, case_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        """测试点 id → 名称（提交结果回填用）。"""
        if not case_ids:
            return {}
        rows = await self.db.execute(
            select(TestCase.id, TestCase.name).where(TestCase.id.in_(case_ids))
        )
        return dict(rows.all())

    async def max_updated_at(
        self, problem_id: uuid.UUID, case_ids: list[uuid.UUID],
    ) -> object | None:
        """集合内最大 updated_at（详情展示用；空集返回 None）。"""
        if not case_ids:
            return None
        return await self.db.scalar(
            select(func.max(TestCase.updated_at)).where(
                TestCase.problem_id == problem_id, TestCase.id.in_(case_ids)
            )
        )
