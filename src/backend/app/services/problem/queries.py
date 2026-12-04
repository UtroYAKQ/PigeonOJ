"""题目查询：题库中心、详情与内容源解析。"""
from __future__ import annotations
import uuid
from app.enums import (
    ProblemScope,

)
from app.core.exceptions import (
    APIError,
    RESOURCE_NOT_FOUND,
)
from app.access import (
    AccessRequest,
    Action,
    Capability,
    Environment,
    PolicySet,
    Scope,
    require,
)
from app.models.problem import (
    Problem,
    ProblemCounter,
)
from app.schemas.problem import (
    ProblemDetail,
    ProblemQuery,
    ProblemSummary,
    TagPublic,
)
from app.services.problem.verification_rules import needs_reverification
from app.services.problem.detail import ProblemDetailData, to_problem_detail

class ProblemQueryCases:

    async def list_published(
        self, query: ProblemQuery, viewer: object | None = None,
    ) -> tuple[list[Problem], int]:

        # scope=mine 全量视图仅 admin；其余用户见所在组织的组织题聚合 ∪ 本人创建的存量题
        visible = await self._policy.visibility_filter(
            await self._actor_for(viewer),
            include_org=query.scope == ProblemScope.MINE,
        )
        return await self.problems.list_published(query, visible)

    async def list_published_page(
        self, query: ProblemQuery, viewer: object | None
    ) -> tuple[list[ProblemSummary], int]:
        """题库中心列表（统一装配）：摘要 + 待复验标记 + 计数 / 作答状态 / 标签。"""
        rows, total = await self.list_published(query, viewer=viewer)
        flags = (
            await self.verification_flags([row.id for row in rows])
            if query.scope == "mine"
            else {}
        )
        items: list[ProblemSummary] = []
        for row in rows:
            item = ProblemSummary.model_validate(row)
            item.needs_reverification = flags.get(row.id, False)
            items.append(item)
        await self.attach_counters(items)
        await self.attach_solve_status(items, viewer)
        await self.attach_tags(items)
        return items, total

    async def get_detail(
        self, problem_id: uuid.UUID, user: object | None, *,
        gates: frozenset[str] = frozenset(),
        environment: Environment | None = None,
        access: PolicySet | None = None,
        scope: Scope | None = None,
    ) -> ProblemDetailData:
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        # 私有题仅创建者 / admin 可见（docs/contracts.md §3.2）；题单 / 比赛等引用上下文
        # 经各自门控后由 Environment.gates 放行，可见性规则统一走 ProblemPolicy。
        if environment is None:
            environment = Environment(gates=gates)
        elif gates:
            environment = Environment(
                now=environment.now,
                contest=environment.contest,
                gates=environment.gates | gates,
            )
        decision = await require(
            access or self._access,
            AccessRequest(
                actor=await self._actor_for(user),
                resource=problem,
                action=Action.VIEW,
                scope=scope or Scope.site(),
                environment=environment,
            ),
        )
        can_manage = decision.can(Capability.MANAGE)
        content = problem
        tags = await self.tags.tags_for(content.id)
        tag_list = [TagPublic.model_validate(t) for t in tags]
        samples = self._samples_view(content)
        counter = await self.db.get(ProblemCounter, problem_id)
        return ProblemDetailData(
            problem=problem,
            samples=samples,
            tags=tag_list,
            can_manage=can_manage,
            needs_reverification=(
                needs_reverification(content) if content.verified_at and content.is_verified else False
            ),
            submission_count=counter.submission_count if counter else 0,
            accepted_count=counter.accepted_count if counter else 0,
            content=content,
            decision=decision,
        )

    async def get_detail_view(
        self, problem_id: uuid.UUID, user: object | None, *,
        gates: frozenset[str] = frozenset(),
        environment: Environment | None = None,
        access: PolicySet | None = None,
        scope: Scope | None = None,
    ) -> ProblemDetail:
        """路由侧装配：详情聚合 + 契约模型转换一步到位。

        路由层经 app/api/deps.py 注入本服务后无需再引用模块级装配函数。
        """
        return to_problem_detail(
            await self.get_detail(
                problem_id,
                user,
                gates=gates,
                environment=environment,
                access=access,
                scope=scope,
            )
        )

    
