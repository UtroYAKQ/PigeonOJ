from __future__ import annotations
import uuid
from app.core.exceptions import (
    APIError,
    RESOURCE_NOT_FOUND,
)
from app.models.problem import (
    Problem,
)
from app.schemas.problem import (
    ProblemDetail,
)
from app.access import Actor
from app.services.problem.detail import to_problem_detail


class ProblemOrganizationCases:
    async def can_manage_org(self, user: object | None, org_id: uuid.UUID) -> bool:
        """组织题可见性门：委托 ProblemPolicy（admin / 组织成员）。

        团队管理者若不隶属该组织，同样返回 False（不可见、不可引用组织题）。
        """
        actor = await Actor.load(user, global_roles=self.role_service, org_roles=self._org_roles)
        return await self._policy.can_manage_org(actor, org_id)

    async def list_org_problems(
        self,
        org_id: uuid.UUID,
        *,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Problem], int]:
        """组织题库列表（组织空间端点；组织成员门由路由层经 OrgService 校验）。"""
        return await self.problems.list_org_problems(
            org_id, keyword=keyword, status=status, page=page, page_size=page_size
        )

    async def get_org_problem_detail(
        self, org_id: uuid.UUID, problem_id: uuid.UUID, user: object | None
    ) -> ProblemDetail:
        """组织题目详情（组织上下文统一入口）：归属校验（题目属于该组织题库）后
        复用题库详情装配（组织成员经 can_manage 全量读写）。"""
        problem = await self.problems.get_by_id(problem_id)
        if problem is None or problem.org_id != org_id:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该组织题库中", 404)
        return to_problem_detail(await self.get_detail(problem_id, user))
