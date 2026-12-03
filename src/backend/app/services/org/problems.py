from __future__ import annotations
import uuid
from app.enums import (
    RoleLevel,
)
from app.models.user import User
from app.schemas.problem import ProblemCreate, ProblemDetail, TeamProblemSummary


class OrgProblemCases:
    async def list_problems(
        self,
        user: User,
        org_id: uuid.UUID,
        *,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[TeamProblemSummary], int]:
        """组织题库列表（组织成员门 + 题库上下文装配）：management 视图回填待复验标记。"""
        await self.require_roles(user, org_id, level=RoleLevel.MEMBER)
        problems = self._require_problems()
        rows, total = await problems.list_org_problems(
            org_id, keyword=keyword, status=status, page=page, page_size=page_size
        )
        items = [TeamProblemSummary.model_validate(row) for row in rows]
        flags = await problems.verification_flags([row.id for row in rows])
        for item in items:
            item.needs_reverification = flags.get(item.id, False)
        await problems.attach_counters(items)
        await problems.attach_tags(items)
        await problems.attach_solve_status(items, user)
        return items, total

    async def create_problem(
        self, user: User, org_id: uuid.UUID, body: ProblemCreate
    ) -> TeamProblemSummary:
        """组织题库直建题目（org_member）：visibility 恒 org_visible，owner_id 为创建人署名。"""
        await self.require_roles(user, org_id, level=RoleLevel.MEMBER)
        problems = self._require_problems()
        problem = await problems.create(user, body, org_id=org_id)
        item = TeamProblemSummary.model_validate(problem)
        await problems.attach_counters([item])
        await problems.attach_tags([item])
        return item

    async def get_problem(
        self, user: User, org_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemDetail:
        """组织题目详情（组织上下文统一入口）：归属校验后复用题库详情装配。

        必须返回完整 `ProblemDetail`（含 can_manage / 样例 / 标签 / 官方题解），
        否则前端编辑页无法通过 can_manage 判定，会把可编辑的组织题误判为无权限。
        """
        await self.require_roles(user, org_id, level=RoleLevel.MEMBER)
        return await self._require_problems().get_org_problem_detail(org_id, problem_id, user)
