"""题单仓储：ProblemSet / ProblemSetItem 数据访问（纯 CRUD，docs/contracts.md §8）。"""
from __future__ import annotations

import uuid
from types import SimpleNamespace

from sqlalchemy import and_, delete, false, func, or_, select, update

from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import (
    ProblemSetStatus,
    ProblemSetVisibility,
    ProblemStatus,
    ProblemVisibility,
)
from app.models.problem import Problem
from app.models.org import Organization
from app.models.team import TeamProblemRef
from app.repositories.problem import team_arrangeable, team_org_problem
from app.models.problem_set import ProblemSet, ProblemSetItem
from app.schemas.problem_set import ProblemSetSummary


class ProblemSetRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, set_id: uuid.UUID) -> ProblemSet | None:
        return await self.db.get(ProblemSet, set_id)

    async def get_by_source(
        self, team_id: uuid.UUID, source_set_id: uuid.UUID
    ) -> ProblemSet | None:
        """同团队同来源题单（导入去重；与部分唯一约束同口径）。"""
        return await self.db.scalar(
            select(ProblemSet).where(
                ProblemSet.team_id == team_id,
                ProblemSet.source_set_id == source_set_id,
            )
        )

    async def get_item(self, set_id: uuid.UUID, problem_id: uuid.UUID) -> ProblemSetItem | None:
        """题单内条目（交题前置校验：题目必须属于该题单）。"""
        return await self.db.scalar(
            select(ProblemSetItem).where(
                ProblemSetItem.problem_set_id == set_id,
                ProblemSetItem.problem_id == problem_id,
            )
        )

    async def create(self, problem_set: ProblemSet) -> ProblemSet:
        self.db.add(problem_set)
        await self.db.flush()
        return problem_set

    async def list_public(
        self, *, page: int, page_size: int, keyword: str | None,
        viewer_id: uuid.UUID | None = None, mine: bool = False,
    ) -> tuple[list[ProblemSet], int]:
        """题单中心：仅 visibility=public 且 status=active 的全站题单；
        mine=true（须登录）改为仅本人创建的未下线全站题单（含私有，题单中心「我的」勾选；
        团队题单属封闭空间不进题单中心）。"""
        conditions = [ProblemSet.status == ProblemSetStatus.ACTIVE]
        if mine and viewer_id is not None:
            conditions.append(ProblemSet.owner_id == viewer_id)
            conditions.append(ProblemSet.team_id.is_(None))
            conditions.append(ProblemSet.org_id.is_(None))
        else:
            conditions.append(ProblemSet.visibility == ProblemSetVisibility.PUBLIC)
        if keyword:
            conditions.append(ProblemSet.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(select(func.count()).select_from(ProblemSet).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(ProblemSet)
                    .where(*conditions)
                    .order_by(ProblemSet.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, int(total)

    async def list_all(
        self, *, page: int, page_size: int, keyword: str | None, status: str | None,
        owner_id: uuid.UUID | None = None,
        ownership: str | None = None,
    ) -> tuple[list[ProblemSet], int]:
        """管理视图题单：含私有与已下线；owner_id 非 None 时仅该创建者（单一所有权模型）；
        ownership 过滤来源：'solo'=全站题单 / 'team'=团队题单 / 'org'=组织题单。"""
        conditions = []
        if owner_id is not None:
            conditions.append(ProblemSet.owner_id == owner_id)
        if ownership == "solo":
            conditions.append(ProblemSet.team_id.is_(None))
            conditions.append(ProblemSet.org_id.is_(None))
        elif ownership == "team":
            conditions.append(ProblemSet.team_id.is_not(None))
        elif ownership == "org":
            conditions.append(ProblemSet.org_id.is_not(None))
        if keyword:
            conditions.append(ProblemSet.title.ilike(f"%{keyword}%"))
        if status is not None:
            conditions.append(ProblemSet.status == status)
        total = (
            await self.db.scalar(select(func.count()).select_from(ProblemSet).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(ProblemSet)
                    .where(*conditions)
                    .order_by(ProblemSet.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, int(total)

    async def list_team(
        self,
        team_id: uuid.UUID,
        *,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
        admin_view: bool = False,
    ) -> tuple[list[ProblemSet], int]:
        """团队题单列表（docs/contracts.md §6.4）：团队题单恒 team_visible，
        全员可见；默认仅未下线；status 显式传入时按值过滤。

        - 团队视图：按 team_id 过滤（status 显式传入时按值过滤）
        - admin 管理视图（admin_view=True）：全部状态（含已下线）
        """
        conditions: list = [ProblemSet.team_id == team_id]
        if status:
            conditions.append(ProblemSet.status == status)
        elif not admin_view:
            conditions.append(ProblemSet.status == ProblemSetStatus.ACTIVE)
        if keyword:
            conditions.append(ProblemSet.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(select(func.count()).select_from(ProblemSet).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(ProblemSet)
                    .where(*conditions)
                    .order_by(ProblemSet.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, int(total)

    async def list_org(
        self,
        org_id: uuid.UUID,
        *,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[ProblemSet], int]:
        """组织预设题单列表：组织成员可见；默认仅未下线，status 显式传入时按值过滤。"""
        conditions: list = [ProblemSet.org_id == org_id]
        if status:
            conditions.append(ProblemSet.status == status)
        else:
            conditions.append(ProblemSet.status == ProblemSetStatus.ACTIVE)
        if keyword:
            conditions.append(ProblemSet.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(select(func.count()).select_from(ProblemSet).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(ProblemSet)
                    .where(*conditions)
                    .order_by(ProblemSet.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, int(total)

    async def org_names(self, org_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        """批量读取组织名（题单列表来源标注用，避免 N+1）。"""
        if not org_ids:
            return {}
        rows = await self.db.execute(
            select(Organization.id, Organization.name).where(Organization.id.in_(org_ids))
        )
        return {org_id: name for org_id, name in rows.all()}

    async def list_team_ref_problem_ids(
        self, team_id: uuid.UUID, problem_ids: list[uuid.UUID]
    ) -> set[uuid.UUID]:
        """批量读取团队已引用的题目 id（导入时一次判定，避免逐题查询）。"""
        if not problem_ids:
            return set()
        rows = await self.db.execute(
            select(TeamProblemRef.problem_id).where(
                TeamProblemRef.team_id == team_id,
                TeamProblemRef.problem_id.in_(problem_ids),
            )
        )
        return set(rows.scalars().all())

    async def add_team_refs(
        self, team_id: uuid.UUID, problem_ids: list[uuid.UUID], referenced_by: uuid.UUID
    ) -> None:
        """批量建立团队题目引用关系（导入一键落库；并发重复由唯一约束兜底）。"""
        if not problem_ids:
            return
        self.db.add_all(
            [
                TeamProblemRef(
                    team_id=team_id, problem_id=problem_id, referenced_by=referenced_by
                )
                for problem_id in problem_ids
            ]
        )
        await self.db.flush()

    async def count_items(self, set_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """题单内题目数（列表页展示用；无条目的题单不计入返回）。"""
        if not set_ids:
            return {}
        rows = await self.db.execute(
            select(ProblemSetItem.problem_set_id, func.count())
            .where(ProblemSetItem.problem_set_id.in_(set_ids))
            .group_by(ProblemSetItem.problem_set_id)
        )
        return {sid: int(count) for sid, count in rows.all()}

    async def archive_by_org(self, org_id: uuid.UUID) -> None:
        """组织解散：该组织预设题单统一下线（软归档，不物理删除）。"""
        await self.db.execute(
            update(ProblemSet)
            .where(
                ProblemSet.org_id == org_id,
                ProblemSet.status != ProblemSetStatus.ARCHIVED,
            )
            .values(status=ProblemSetStatus.ARCHIVED)
            .execution_options(synchronize_session=False)
        )
        await self.db.flush()

    async def count_by_teams(self, team_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """批量统计各团队的题单数（团队空间管理端展示用）。"""
        if not team_ids:
            return {}
        rows = await self.db.execute(
            select(ProblemSet.team_id, func.count())
            .where(ProblemSet.team_id.in_(team_ids))
            .group_by(ProblemSet.team_id)
        )
        return {team_id: int(count) for team_id, count in rows.all()}

    async def list_items_with_problem(
        self, set_id: uuid.UUID, *, offset: int | None = None, limit: int | None = None,
        team_id: uuid.UUID | None = None,
    ) -> list[tuple[ProblemSetItem, SimpleNamespace]]:
        """题单内条目（仅列表所需元信息），按 sort_order、加入时间排序。

        题单详情只用 id / title / difficulty / 时间与内存限制，不读取题面大字段。
        """
        stmt = (
            select(
                ProblemSetItem,
                Problem.id,
                Problem.title,
                Problem.org_id,
                Problem.difficulty,
                Problem.time_limit_ms,
                Problem.memory_limit_mb,
                Problem.status,
                Problem.visibility,
                Problem.owner_id,
                (team_org_problem(team_id) if team_id is not None else false()).label("in_team_org"),
            )
            .join(Problem, Problem.id == ProblemSetItem.problem_id)
            .where(ProblemSetItem.problem_set_id == set_id)
            .order_by(ProblemSetItem.sort_order, ProblemSetItem.created_at)
        )
        if offset is not None:
            stmt = stmt.offset(offset)
        if limit is not None:
            stmt = stmt.limit(limit)
        rows = await self.db.execute(stmt)
        return [
            (
                item,
                SimpleNamespace(
                    id=problem_id,
                    title=title,
                    org_id=org_id,
                    difficulty=difficulty,
                    time_limit_ms=time_limit_ms,
                    memory_limit_mb=memory_limit_mb,
                    status=status,
                    visibility=visibility,
                    owner_id=owner_id,
                    in_team_org=in_team_org,
                ),
            )
            for (
                item,
                problem_id,
                title,
                org_id,
                difficulty,
                time_limit_ms,
                memory_limit_mb,
                status,
                visibility,
                owner_id,
                in_team_org,
            ) in rows.all()
        ]

    async def list_item_problem_ids(self, set_id: uuid.UUID) -> list[uuid.UUID]:
        """题单内条目 id（按 sort_order、加入时间排序，供分页与增量编排）。"""
        rows = await self.db.execute(
            select(ProblemSetItem.problem_id)
            .where(ProblemSetItem.problem_set_id == set_id)
            .order_by(ProblemSetItem.sort_order, ProblemSetItem.created_at)
        )
        return list(rows.scalars())

    async def get_max_sort_order(self, set_id: uuid.UUID) -> int | None:
        return await self.db.scalar(
            select(func.max(ProblemSetItem.sort_order)).where(
                ProblemSetItem.problem_set_id == set_id
            )
        )

    async def create_item(self, item: ProblemSetItem) -> ProblemSetItem:
        self.db.add(item)
        await self.db.flush()
        return item

    async def create_items(self, items: list[ProblemSetItem]) -> None:
        """批量创建题单条目（整页批量编排单事务追加）。"""
        if not items:
            return
        self.db.add_all(items)
        await self.db.flush()

    async def delete_item(self, set_id: uuid.UUID, problem_id: uuid.UUID) -> None:
        await self.db.execute(
            delete(ProblemSetItem).where(
                ProblemSetItem.problem_set_id == set_id,
                ProblemSetItem.problem_id == problem_id,
            )
        )
        await self.db.flush()

    async def delete_items(
        self, set_id: uuid.UUID, problem_ids: list[uuid.UUID]
    ) -> None:
        """批量移除题单内条目（整页批量编排单事务删除）。"""
        if not problem_ids:
            return
        await self.db.execute(
            delete(ProblemSetItem).where(
                ProblemSetItem.problem_set_id == set_id,
                ProblemSetItem.problem_id.in_(problem_ids),
            )
        )
        await self.db.flush()

    async def set_item_orders(
        self, set_id: uuid.UUID, ordered_ids: list[uuid.UUID]
    ) -> None:
        """批量重排题单内条目 sort_order（增量编排移动 / 重排）。"""
        for order, problem_id in enumerate(ordered_ids):
            await self.db.execute(
                update(ProblemSetItem)
                .where(
                    ProblemSetItem.problem_set_id == set_id,
                    ProblemSetItem.problem_id == problem_id,
                )
                .values(sort_order=order)
            )
        await self.db.flush()

    async def replace_items(
        self, set_id: uuid.UUID, items: list[ProblemSetItem], added_by: uuid.UUID
    ) -> None:
        """全量替换题单内题目列表（单事务：先删后插）。"""
        await self.db.execute(delete(ProblemSetItem).where(ProblemSetItem.problem_set_id == set_id))
        for item in items:
            item.added_by = added_by
        self.db.add_all(items)
        await self.db.flush()

    async def list_accessible_problems(
        self,
        problem_ids: list[uuid.UUID],
        viewer_id: uuid.UUID | None = None,
        see_all: bool = False,
        *,
        set_id: uuid.UUID | None = None,
        team_id: uuid.UUID | None = None,
        org_id: uuid.UUID | None = None,
    ) -> list[Problem]:
        """按 id 批量取可加入题单的题目（编排候选校验）。

        规则：须为已发布；全站题单只收全站公开题 / 创建者本人私有题（admin 同权）；
        团队题单额外放开该团队已引用题目；
        组织题单只收本组织组织题 + 全站公开题（他组织题 / 私有全站题不可加入）。
        未发布（草稿）/ 已归档的题目一律不可加入。
        """
        if not problem_ids:
            return []
        conditions: list = [
            Problem.id.in_(problem_ids),
            Problem.status == ProblemStatus.PUBLISHED,
        ]
        if team_id is not None:
            conditions.append(team_arrangeable(team_id, viewer_id, set_id=set_id))
        elif org_id is not None:
            # 组织题单：本组织组织题 + 全站公开题（隔离不因 admin 放开）
            conditions.append(
                or_(
                    Problem.org_id == org_id,
                    and_(
                        Problem.org_id.is_(None),
                        Problem.visibility == ProblemVisibility.PUBLIC,
                    ),
                )
            )
        else:
            # 全站题单排除组织封闭空间题目（隔离不因 admin 放开）
            conditions.append(Problem.org_id.is_(None))
            if not see_all:
                if viewer_id is None:
                    return []
                conditions.append(
                    or_(
                        Problem.visibility == ProblemVisibility.PUBLIC,
                        Problem.owner_id == viewer_id,
                    )
                )
        return list(
            (await self.db.execute(select(Problem).where(*conditions))).scalars()
        )


def to_summary(
    problem_set: ProblemSet, item_count: int, *, source_org_name: str | None = None
) -> ProblemSetSummary:
    """ORM 行 → 列表契约模型（item_count / 来源组织名由调用方批量注入）。"""
    return ProblemSetSummary(
        id=problem_set.id,
        title=problem_set.title,
        description=problem_set.description,
        visibility=problem_set.visibility,
        status=problem_set.status,
        owner_id=problem_set.owner_id,
        team_id=problem_set.team_id,
        org_id=problem_set.org_id,
        source_org_id=problem_set.source_org_id,
        source_set_id=problem_set.source_set_id,
        source_org_name=source_org_name,
        item_count=item_count,
        created_at=problem_set.created_at,
        updated_at=problem_set.updated_at,
    )
