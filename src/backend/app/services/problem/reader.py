"""题目取数入口（跨模块只读）。"""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.models.problem import Problem
from app.repositories.problem import ProblemRepository


async def get_problem(db: AsyncSession, problem_id: uuid.UUID) -> Problem:
    problem = await ProblemRepository(db).get_by_id(problem_id)
    if problem is None:
        raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
    return problem