from __future__ import annotations
import uuid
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
from app.access import (
    Actor,
)
from app.access import ProblemPolicy
from app.access.ports import OrgRolePort
from app.services.roles import RoleService
from app.models.problem import (
    Problem,
)
from app.repositories.bookmark import BookmarkRepository
from app.repositories.problem import ProblemRepository
from app.repositories.tag import TagRepository
from app.repositories.test_case import TestCaseRepository
from app.repositories.verification import VerificationRepository
from app.services.problem.permissions import can_manage_problem


class ProblemBase:
    def __init__(self, db: AsyncSession, *, org_roles: OrgRolePort | None = None) -> None:
        self.db = db
        self.role_service = RoleService(db)
        self.problems = ProblemRepository(db)
        self.tags = TagRepository(db)
        self.verifications = VerificationRepository(db)
        self.test_cases = TestCaseRepository(db)
        self._org_roles = org_roles or RoleService(db)
        self._policy = ProblemPolicy()
        self.bookmarks = BookmarkRepository(db)

    async def _is_site_admin(self, user: object | None) -> bool:
        if user is None:
            return False
        return (await Actor.load(user, global_roles=self.role_service)).is_admin

    async def _require_editable(self, user: object, problem_id: uuid.UUID, *, action: str) -> Problem:
        """管理权 + 归档守卫：「归档题目不可{action}」为编辑类操作统一前置。"""
        problem = await self.require_manage(user, problem_id)
        if problem.status == ProblemStatus.ARCHIVED:
            raise APIError(RESOURCE_STATE_CONFLICT, f"归档题目不可{action}", 409)
        return problem

    async def require_manage(self, user: object, problem_id: uuid.UUID) -> Problem:
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)

        if not await can_manage_problem(self.db, user, problem, org_roles=self._org_roles):
            raise APIError(AUTH_FORBIDDEN, "无权限", 403)
        return problem
