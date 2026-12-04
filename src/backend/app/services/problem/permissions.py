"""题目取数与权限判定入口（跨模块兼容）。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.models.problem import Problem
from app.repositories.problem import ProblemRepository
from app.access import Actor
from app.access import ProblemPolicy
from app.access.ports import OrgRolePort
from app.services.roles import RoleService


async def get_problem(db: AsyncSession, problem_id: uuid.UUID) -> Problem:
    problem = await ProblemRepository(db).get_by_id(problem_id)
    if problem is None:
        raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
    return problem


async def can_manage_problem(
    db: AsyncSession,
    user: object,
    problem: Problem,
    org_roles: OrgRolePort | None = None,
) -> bool:
    """跨模块兼容入口：唯一管理权判定走 ProblemPolicy。"""
    roles = org_roles or RoleService(db)
    actor = await Actor.load(
        user,
        global_roles=RoleService(db),
        org_roles=roles,
    )
    return await ProblemPolicy().can_manage(actor, problem)