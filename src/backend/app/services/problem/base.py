from __future__ import annotations
import uuid
from types import SimpleNamespace
from sqlalchemy.ext.asyncio import AsyncSession
from app.enums import (
    ProblemStatus,
)
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.services.access import (
    Actor,
)
from app.services.access.policies import ProblemPolicy
from app.services.ports import OrgRolePort
from app.services.roles import RoleService
from app.models.problem import (
    Problem,
)
from app.repositories.problem import (
    BookmarkRepository,
    ProblemRepository,
    TagRepository,
    VerificationRepository,
)
from app.repositories.judge import TestCaseRepository
from app.schemas.problem import (
    TagPublic,
)
from app.services.problem.verification import needs_reverification
from app.services.problem.permissions import can_manage_problem


class ProblemBase:
    def __init__(self, db: AsyncSession, *, org_roles: OrgRolePort | None = None) -> None:
        self.db = db
        self.problems = ProblemRepository(db)
        self.tags = TagRepository(db)
        self.verifications = VerificationRepository(db)
        self.test_cases = TestCaseRepository(db)
        self._org_roles = org_roles or RoleService(db)
        self._policy = ProblemPolicy()
        self.bookmarks = BookmarkRepository(db)

    async def _is_admin(self, user: object | None) -> bool:
        if user is None:
            return False
        return (await Actor.load(self.db, user)).is_admin

    async def _require_editable(self, user: object, problem_id: uuid.UUID, *, action: str) -> Problem:
        """管理权 + 归档守卫：「归档题目不可{action}」为编辑类操作统一前置。"""
        problem = await self._require_manage(user, problem_id)
        if problem.status == ProblemStatus.ARCHIVED:
            raise APIError(RESOURCE_STATE_CONFLICT, f"归档题目不可{action}", 409)
        return problem

    async def _require_manage(self, user: object, problem_id: uuid.UUID) -> Problem:
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)

        if not await can_manage_problem(self.db, user, problem, org_roles=self._org_roles):
            raise APIError(AUTH_FORBIDDEN, "无权限", 403)
        return problem

    async def verification_flags(self, problem_ids: list[uuid.UUID]) -> dict[uuid.UUID, bool]:
        """返回 {problem_id: needs_reverification} 用于 scope=mine 列表。

        精确判定：存在暂存改动（pending 非NULL）或样例晚于最近验题通过时间。
        """
        if not problem_ids:
            return {}
        rows = await self.problems.verification_snapshot_fields(problem_ids)
        flags: dict[uuid.UUID, bool] = {}
        for row in rows:
            snapshot = SimpleNamespace(
                verified_at=row.verified_at,
                samples_updated_at=row.samples_updated_at,
                pending_case_ids=row.pending_case_ids,
                pending_spj_oss_id=row.pending_spj_oss_id,
            )
            flags[row.id] = needs_reverification(snapshot)
        return flags

    async def attach_counters(self, summaries: list) -> None:
        """按 id 批量回填通过率计数到 ProblemSummary（无计数行保持 0；API 层调用）。"""
        ids = {item.id for item in summaries}
        if not ids:
            return
        counters = await self.problems.counters_for(list(ids))
        for item in summaries:
            counter = counters.get(item.id)
            if counter is not None:
                item.submission_count = counter.submission_count
                item.accepted_count = counter.accepted_count

    async def attach_solve_status(self, summaries: list, viewer: object | None) -> None:
        """按 viewer 批量回填题库列表作答状态（未提交过的题保持 None=未提交过；API 层调用）。"""
        viewer_id = getattr(viewer, "id", None)
        if viewer_id is None or not summaries:
            return
        status_map = await self.problems.solve_status_map(
            viewer_id, [item.id for item in summaries]
        )
        for item in summaries:
            if item.id in status_map:
                item.solved = status_map[item.id]

    async def attach_tags(self, summaries: list) -> None:
        """按 id 批量回填标签（含 color）到 ProblemSummary；API 层调用。"""
        ids = {item.id for item in summaries}
        if not ids:
            return
        tags_map = await self.verifications.tags_for_problems(list(ids))
        for item in summaries:
            tags = tags_map.get(item.id, [])
            item.tags = [TagPublic.model_validate(t) for t in tags]

    
