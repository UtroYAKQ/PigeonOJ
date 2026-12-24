from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.access import (
    AccessRequest,
    Action,
    PolicySet,
    ProblemPolicy,
    require,
    require_site_admin,
)
from app.access.ports import OrgRolePort
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT
from app.enums import ProblemStatus
from app.models.problem import Problem
from app.models.user import User
from app.repositories.bookmark import BookmarkRepository
from app.repositories.problem import ProblemRepository
from app.repositories.problem_access import ProblemAccessRepository
from app.repositories.tag import TagRepository
from app.repositories.test_case import TestCaseRepository
from app.repositories.verification import VerificationRepository
from app.services.actor_scope import ActorScope
from app.services.roles import RoleService


class ProblemBase(ActorScope):
    def __init__(self, db: AsyncSession, *, org_roles: OrgRolePort | None = None) -> None:
        self.db = db
        self.role_service = RoleService(db)
        self.problems = ProblemRepository(db)
        self.tags = TagRepository(db)
        self.verifications = VerificationRepository(db)
        self.test_cases = TestCaseRepository(db)
        self._org_roles = org_roles or RoleService(db)
        self._policy = ProblemPolicy()
        self._access = PolicySet(self._policy)
        self.bookmarks = BookmarkRepository(db)
        self.problem_access = ProblemAccessRepository(db)
        self._init_actor_scope(
            global_roles=self.role_service,
            org_roles=self._org_roles,
        )


    async def _require_editable(self, user: object, problem_id: uuid.UUID, *, action: str, lock: bool = False) -> Problem:
        """管理权 + 归档守卫：「归档题目不可{action}」为编辑类操作统一前置。"""
        problem = await self.require_manage(user, problem_id)
        if lock:
            # Serialize changes with in-flight reference result publication.
            await self.db.refresh(problem, with_for_update=True)
        if problem.status == ProblemStatus.ARCHIVED:
            raise APIError(RESOURCE_STATE_CONFLICT, f"归档题目不可{action}", 409)
        return problem

    async def require_manage(self, user: object, problem_id: uuid.UUID) -> Problem:
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        await require(
            self._access,
            AccessRequest(
                actor=await self._actor_for(user),
                resource=problem,
                action=Action.MANAGE,
            ),
        )
        return problem
    async def require_site_admin(self, user: User) -> None:
        """断言站点管理员（创建全站题等全站级操作）。"""
        await require_site_admin(await self._actor_for(user))