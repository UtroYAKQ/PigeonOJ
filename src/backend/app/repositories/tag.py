"""题目标签仓储。"""
from __future__ import annotations
import uuid
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.enums import (
    TagStatus,
)
from app.models.problem import (
    ProblemTag,
    ProblemTagRelation,
)

class TagRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, tag_id: uuid.UUID) -> ProblemTag | None:
        return await self.db.get(ProblemTag, tag_id)

    async def get_by_name(self, name: str) -> ProblemTag | None:
        return await self.db.scalar(select(ProblemTag).where(ProblemTag.name == name))

    async def create(self, tag: ProblemTag) -> ProblemTag:
        self.db.add(tag)
        await self.db.flush()
        return tag

    async def list_active(self) -> list[ProblemTag]:
        return list(
            (
                await self.db.execute(
                    select(ProblemTag)
                    .where(ProblemTag.status == TagStatus.ACTIVE)
                    .order_by(ProblemTag.name)
                )
            ).scalars()
        )

    async def list_page(
        self, keyword: str | None, page: int, page_size: int
    ) -> tuple[list[ProblemTag], int]:
        """激活标签分页列表（支持 keyword 搜索）。"""
        where = [ProblemTag.status == TagStatus.ACTIVE]
        if keyword:
            where.append(ProblemTag.name.ilike(f"%{keyword}%"))
        total = await self.db.scalar(select(func.count()).select_from(ProblemTag).where(*where)) or 0
        rows = list(
            (
                await self.db.execute(
                    select(ProblemTag)
                    .where(*where)
                    .order_by(ProblemTag.name)
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, total

    async def list_all_page(
        self, keyword: str | None, page: int, page_size: int
    ) -> tuple[list[ProblemTag], int]:
        """管理分页列表：含已归档（激活在前、归档在后，组内按名称），支持 keyword 模糊。"""
        where = []
        if keyword:
            where.append(ProblemTag.name.ilike(f"%{keyword}%"))
        total = await self.db.scalar(select(func.count()).select_from(ProblemTag).where(*where)) or 0
        rows = list(
            (
                await self.db.execute(
                    select(ProblemTag)
                    .where(*where)
                    .order_by(ProblemTag.status, ProblemTag.name)
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, total

    async def list_by_names(self, names: list[str]) -> list[ProblemTag]:
        return list(
            (await self.db.execute(select(ProblemTag).where(ProblemTag.name.in_(names)))).scalars()
        )

    async def tag_names(self, problem_id: uuid.UUID) -> list[str]:
        return list(
            (
                await self.db.execute(
                    select(ProblemTag.name)
                    .join(ProblemTagRelation, ProblemTagRelation.tag_id == ProblemTag.id)
                    .where(ProblemTagRelation.problem_id == problem_id)
                    .order_by(ProblemTag.name)
                )
            ).scalars()
        )

    async def tags_for(self, problem_id: uuid.UUID) -> list[ProblemTag]:
        """返回题目标签 ORM 对象列表（id/name/color）。"""
        rows = (
            await self.db.execute(
                select(ProblemTag)
                .join(ProblemTagRelation, ProblemTagRelation.tag_id == ProblemTag.id)
                .where(ProblemTagRelation.problem_id == problem_id)
                .order_by(ProblemTag.name)
            )
        ).scalars()
        return list(rows)

    async def tags_for_problems(
        self, problem_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, list[ProblemTag]]:
        """批量返回题目标签对象；无标签的题目不在字典中。"""
        if not problem_ids:
            return {}
        rows = (
            await self.db.execute(
                select(ProblemTag, ProblemTagRelation.problem_id)
                .join(ProblemTagRelation, ProblemTagRelation.tag_id == ProblemTag.id)
                .where(ProblemTagRelation.problem_id.in_(problem_ids))
                .order_by(ProblemTag.name)
            )
        ).all()
        result: dict[uuid.UUID, list[ProblemTag]] = {}
        for tag, pid in rows:
            result.setdefault(pid, []).append(tag)
        return result

    async def delete_relations(self, problem_id: uuid.UUID) -> None:
        await self.db.execute(delete(ProblemTagRelation).where(ProblemTagRelation.problem_id == problem_id))

    async def add_relation(self, problem_id: uuid.UUID, tag_id: uuid.UUID) -> None:
        self.db.add(ProblemTagRelation(problem_id=problem_id, tag_id=tag_id))
        await self.db.flush()

    async def add_relations(self, problem_id: uuid.UUID, tag_ids: list[uuid.UUID]) -> None:
        """批量建立题目-标签关系（单次 flush，替代逐标签往返）。"""
        for tag_id in tag_ids:
            self.db.add(ProblemTagRelation(problem_id=problem_id, tag_id=tag_id))
        await self.db.flush()
