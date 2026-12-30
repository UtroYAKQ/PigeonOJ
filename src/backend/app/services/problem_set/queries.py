"""题单域查询：题单中心、管理列表、详情与团队详情。"""
from __future__ import annotations
import uuid
from app.access import AccessRequest, Action, Environment, PolicySet, ProblemGrant, ProblemPolicy, require
from app.core.exceptions import APIError, AUTH_NOT_LOGGED_IN, RESOURCE_NOT_FOUND
from app.enums import ProblemStatus
from app.models.problem_set import ProblemSet
from app.models.user import User
from app.repositories.problem_set import to_summary
from app.schemas.problem import ProblemDetail
from app.schemas.problem_set import (
    ProblemSetDetail,
    ProblemSetItemOut,
    ProblemSetSummary,
)
from app.services.problem import to_problem_detail

class ProblemSetQueryCases:

    async def list_center(
        self, *, page: int, page_size: int, keyword: str | None,
        viewer: User | None = None, mine: bool = False,
    ) -> tuple[list[ProblemSetSummary], int]:
        """题单中心：仅公开且未下线的全站题单；mine=true（须登录）改为仅本人未下线题单（含私有）。"""
        if mine and viewer is None:
            raise APIError(AUTH_NOT_LOGGED_IN, "查看我的题单需要登录", 401)
        rows, total = await self.repo.list_public(
            page=page, page_size=page_size, keyword=keyword,
            viewer_id=getattr(viewer, "id", None), mine=mine,
        )
        counts = await self.repo.count_items([row.id for row in rows])
        return [to_summary(row, counts.get(row.id, 0)) for row in rows], total

    async def list_manage(
        self, *, page: int, page_size: int, keyword: str | None,
        status: str | None, ownership: str | None = None,
    ) -> tuple[list[ProblemSetSummary], int]:
        """管理视图：admin 全量题单（单一所有权模型），含私有与已下线；
        ownership 过滤来源（solo=全站题单 / team=团队题单 / org=组织题单）。"""
        rows, total = await self.repo.list_all(
            page=page, page_size=page_size, keyword=keyword, status=status,
            owner_id=None, ownership=ownership,
        )
        counts = await self.repo.count_items([row.id for row in rows])
        org_names = await self.repo.org_names(
            [row.source_org_id for row in rows if row.source_org_id is not None]
        )
        return [
            to_summary(
                row,
                counts.get(row.id, 0),
                source_org_name=org_names.get(row.source_org_id) if row.source_org_id else None,
            )
            for row in rows
        ], total

    async def list_org(
        self,
        *,
        org_id: uuid.UUID,
        page: int,
        page_size: int,
        keyword: str | None,
        status: str | None,
    ) -> tuple[list[ProblemSetSummary], int]:
        """组织预设题单列表（组织成员可见；默认仅未下线，status 显式传入时按值过滤）。"""
        rows, total = await self.repo.list_org(
            org_id,
            page=page,
            page_size=page_size,
            keyword=keyword,
            status=status,
        )
        counts = await self.repo.count_items([row.id for row in rows])
        return [to_summary(row, counts.get(row.id, 0)) for row in rows], total

    async def get_detail(
        self, set_id: uuid.UUID, viewer: User | None,
        *, page: int = 1, page_size: int = 20,
    ) -> ProblemSetDetail:
        """题目详情：匿名可看公开题单；条目按 sort_order 分页展示；登录请求带 per-user 作答状态。"""
        problem_set = await self._get_visible(set_id, viewer)
        return await self.get_detail_for_team(
            problem_set, viewer, page=page, page_size=page_size
        )

    async def get_org_detail(
        self, org_id: uuid.UUID, set_id: uuid.UUID, viewer: User | None,
        *, page: int = 1, page_size: int = 20,
    ) -> ProblemSetDetail:
        """组织预设题单详情：归属校验后复用题单详情装配（组织成员门由组织空间前置）。"""
        problem_set = await self.repo.get_by_id(set_id)
        if problem_set is None or problem_set.org_id != org_id:
            raise APIError(RESOURCE_NOT_FOUND, "题单不存在", 404)
        await require(self._access, AccessRequest(
            actor=await self._actor_for(viewer), resource=problem_set, action=Action.VIEW,
        ))
        return await self.get_detail_for_team(
            problem_set, viewer, page=page, page_size=page_size
        )

    async def get_detail_for_team(
        self, problem_set: ProblemSet, viewer: User | None,
        *, page: int = 1, page_size: int = 20,
    ) -> ProblemSetDetail:
        """团队题单详情装配（团队空间端点复用；可见性 / 归属门由团队门面前置完成）：
        条目按 sort_order 分页展示、登录请求带 per-user 作答状态、can_manage=团队管理。"""
        all_ids = await self.repo.list_item_problem_ids(problem_set.id)
        solved_map = (
            await self.problems.solve_status_map(viewer.id, all_ids)
            if viewer is not None and all_ids
            else {}
        )
        rows = await self.repo.list_items_with_problem(
            problem_set.id,
            offset=(page - 1) * page_size,
            limit=page_size,
            team_id=problem_set.team_id,
        )
        actor = await self._actor_for(viewer)
        access = PolicySet(ProblemPolicy())
        items: list[ProblemSetItemOut] = []
        for item, problem in rows:
            if problem_set.team_id is not None:
                # 团队题单的单题详情先校验发布和当前团队的所属组织。
                can_open = ProblemPolicy.distributed_gates(problem) is not None
            elif problem_set.org_id is not None and problem.org_id not in (None, problem_set.org_id):
                can_open = False
            else:
                # 全站题单经其上下文分发；组织预设题单跳转裸题/组织题库。
                environment = Environment(gates=ProblemPolicy.distribution()) if problem_set.org_id is None else Environment.empty()
                can_open = (await access.decide(AccessRequest(
                    actor=actor, resource=problem, action=Action.VIEW, environment=environment,
                ))).allowed
            items.append(ProblemSetItemOut(
                problem_id=problem.id,
                title=problem.title,
                org_id=problem.org_id,
                difficulty=problem.difficulty,
                time_limit_ms=problem.time_limit_ms,
                memory_limit_mb=problem.memory_limit_mb,
                sort_order=item.sort_order,
                solved=solved_map.get(problem.id),
                unavailable=problem.status != ProblemStatus.PUBLISHED or not can_open,
                can_open=can_open,
            ))
        owner = await self.db.get(User, problem_set.owner_id)
        source_org_names = (
            await self.repo.org_names([problem_set.source_org_id])
            if problem_set.source_org_id is not None
            else {}
        )
        return ProblemSetDetail(
            **to_summary(
                problem_set,
                len(all_ids),
                source_org_name=(
                    source_org_names.get(problem_set.source_org_id)
                    if problem_set.source_org_id is not None
                    else None
                ),
            ).model_dump(),
            items=items,
            item_ids=all_ids,
            items_total=len(all_ids),
            solved_count=sum(1 for pid in all_ids if solved_map.get(pid)),
            page=page,
            page_size=page_size,
            can_manage=await self._can_manage(viewer, problem_set),
            owner_name=owner.nickname if owner else "",
        )
    async def get_problem_detail(
        self, set_id: uuid.UUID, problem_id: uuid.UUID, viewer: User | None
    ) -> ProblemDetail:
        """题单内题目详情（统一入口）：归属校验通过后复用题库详情装配。"""
        await self.ensure_set_problem(set_id, problem_id, viewer)
        # 私有题豁免：题单可见 + 归属校验即题目访问门（Environment.gates）
        detail = await self._require_problem_detail().get_detail(
            problem_id, viewer, grant=ProblemGrant.global_set(viewer, problem_id, Action.VIEW)
        )
        return to_problem_detail(detail)
