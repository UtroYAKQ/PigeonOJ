from __future__ import annotations
import uuid
from app.enums import (
    ProblemScope,
    ProblemStatus,
    OrgStatus,
    ProblemVisibility,
    RoleCode,
    TagStatus,
)
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    PARAM_FORMAT_INVALID,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.services.access import (
    GATE_ORG,
    GATE_VISIBILITY,
    Action,
    Actor,
    Capability,
    Environment,
    Scope,
)
from app.models.problem import (
    Problem,
    ProblemCounter,
)
from app.models.org import Organization
from app.schemas.problem import (
    ProblemCreate,
    ProblemDetail,
    ProblemQuery,
    ProblemSummary,
    ProblemUpdate,
    TagPublic,
)
from app.utils.datetime import utcnow
from app.services.problem.verification import needs_reverification
from app.services.problem.detail import ProblemDetailData, to_problem_detail


class ProblemCrudCases:
    async def list_published(
        self, query: ProblemQuery, viewer: object | None = None,
    ) -> tuple[list[Problem], int]:
        viewer_id = getattr(viewer, "id", None)
        # scope=mine 全量视图仅 admin；其余用户见所在组织的组织题聚合 ∪ 本人创建的存量题
        see_all = await self._is_admin(viewer)
        org_ids: list[uuid.UUID] = []
        if query.scope == ProblemScope.MINE and not see_all and viewer_id is not None:
            org_ids = await self._org_roles.org_ids_with_roles(
                viewer_id, {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER}
            )
        return await self.problems.list_published(query, viewer_id, see_all, org_ids)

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

    

    async def create(self, user: object, body: ProblemCreate, *, org_id: uuid.UUID | None = None) -> Problem:
        """创建题目。全站题（org_id 为空）：仅站点 admin（tutor 已下线，公开内容收归 admin）；
        组织题（org_id 非空）：org_member 门，visibility 恒 org_visible，owner_id 为创建人署名。
        团队直建已移除——团队题目只来自引用（薄引用壳行，docs/contracts.md §6）。"""
        if org_id is not None:
            org = await self.db.get(Organization, org_id)
            if org is None or org.status != OrgStatus.ACTIVE:
                raise APIError(RESOURCE_NOT_FOUND, "组织不存在", 404)
            codes = set(await self._org_roles.org_role_codes(user.id, org_id))
            if not ({RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER} & codes) and not await self._is_admin(user):
                raise APIError(AUTH_FORBIDDEN, "无权限在该组织创建题目", 403)

            visibility: str = ProblemVisibility.ORG_VISIBLE
        else:
            if not await self._is_admin(user):
                raise APIError(AUTH_FORBIDDEN, "无权限创建全站题目", 403)
            if body.visibility not in (ProblemVisibility.PRIVATE, ProblemVisibility.PUBLIC):
                raise APIError(PARAM_FORMAT_INVALID, "全站题目可见性须为 private/public", 400)
            visibility = body.visibility
        problem = Problem(
            title=body.title,
            background=body.background,
            description=body.description,
            input_description=body.input_description,
            output_description=body.output_description,
            note=body.note,
            solution=body.solution,
            visibility=visibility,
            time_limit_ms=body.time_limit_ms,
            memory_limit_mb=body.memory_limit_mb,
            difficulty=body.difficulty,
            owner_id=user.id,
            org_id=org_id,
        )
        problem = await self.problems.create(problem)
        if body.tags:
            await self._sync_tags(problem.id, body.tags)
        return problem

    async def update(self, user: object, problem_id: uuid.UUID, body: ProblemUpdate) -> Problem:
        problem = await self._require_editable(user, problem_id, action="编辑")
        if body.title is not None:
            problem.title = body.title
        if body.background is not None:
            problem.background = body.background
        if body.description is not None:
            problem.description = body.description
        if body.input_description is not None:
            problem.input_description = body.input_description
        if body.output_description is not None:
            problem.output_description = body.output_description
        if body.note is not None:
            problem.note = body.note or None
        if body.solution is not None:
            problem.solution = body.solution
        if body.visibility is not None:
            # 可见性不得越分支切换（docs/contracts.md §3.2）：组织题恒 org_visible（不可改），
            # 全站题在 public/private 之间可切换。
            if problem.org_id is not None:
                allowed = (ProblemVisibility.ORG_VISIBLE,)
            else:
                allowed = (ProblemVisibility.PRIVATE, ProblemVisibility.PUBLIC)
            if body.visibility not in allowed:
                raise APIError(PARAM_FORMAT_INVALID, "题目可见性不可跨分支修改", 400)
            problem.visibility = body.visibility
        if body.time_limit_ms is not None:
            problem.time_limit_ms = body.time_limit_ms
        if body.memory_limit_mb is not None:
            problem.memory_limit_mb = body.memory_limit_mb
        if body.difficulty is not None:
            problem.difficulty = body.difficulty
        if body.tags is not None:
            await self._sync_tags(problem.id, body.tags)
        problem.updated_at = utcnow()
        await self.db.flush()
        return problem

    async def publish(self, user: object, problem_id: uuid.UUID) -> Problem:
        problem = await self._require_manage(user, problem_id)
        if problem.status == ProblemStatus.ARCHIVED:
            raise APIError(RESOURCE_STATE_CONFLICT, "已归档题目不可发布", 409)
        if not problem.is_verified:
            raise APIError(RESOURCE_STATE_CONFLICT, "题目未验题，不可发布", 409)
        if not problem.active_case_ids:
            raise APIError(RESOURCE_STATE_CONFLICT, "题目无正式测试点，不可发布", 409)
        if problem.pending_case_ids is not None:
            raise APIError(RESOURCE_STATE_CONFLICT, "测试点存在待验证的改动，请重新验题", 409)
        if problem.pending_spj_oss_id is not None:
            raise APIError(RESOURCE_STATE_CONFLICT, "特判程序存在待验证的改动，请重新验题", 409)
        if problem.verified_at and problem.samples_updated_at and problem.samples_updated_at > problem.verified_at:
            raise APIError(RESOURCE_STATE_CONFLICT, "样例在验题通过后被修改，请重新验题", 409)
        problem.status = ProblemStatus.PUBLISHED
        problem.published_at = utcnow()
        problem.updated_at = utcnow()
        await self.db.flush()
        return problem

    async def archive(self, user: object, problem_id: uuid.UUID) -> Problem:
        problem = await self._require_manage(user, problem_id)
        if problem.status == ProblemStatus.ARCHIVED:
            raise APIError(RESOURCE_STATE_CONFLICT, "题目已归档", 409)
        problem.status = ProblemStatus.ARCHIVED
        problem.updated_at = utcnow()
        await self.db.flush()
        return problem

    async def get_detail(
        self, problem_id: uuid.UUID, user: object | None, *,
        bypass_visibility: bool = False, bypass_org_gate: bool = False
    ) -> ProblemDetailData:
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        # 私有题仅创建者 / admin 可见（docs/contracts.md §3.2）；题单 / 比赛等引用上下文
        # 经各自门控后由 Environment.gates 放行，可见性规则统一走 ProblemPolicy。
        gates: set[str] = set()
        if bypass_visibility:
            gates.add(GATE_VISIBILITY)
        if bypass_org_gate:
            gates.add(GATE_ORG)
        environment = Environment(gates=frozenset(gates))
        decision = await self._policy.authorize(
            await Actor.load(self.db, user, org_roles=self._org_roles),
            problem,
            Scope.site(),
            environment,
            Action.VIEW,
        )
        if not decision.allowed:
            raise APIError(
                decision.code or AUTH_FORBIDDEN,
                decision.message or "无权限",
                decision.http_status,
            )
        can_manage = decision.can(Capability.MANAGE)
        content = await self.resolve_content(problem)
        tags = await self.verifications.tags_for(content.id)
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
        self, problem_id: uuid.UUID, user: object | None, *, bypass_visibility: bool = False
    ) -> ProblemDetail:
        """路由侧装配：详情聚合 + 契约模型转换一步到位。

        路由层经 app/api/deps.py 注入本服务后无需再引用模块级装配函数。
        """
        return to_problem_detail(await self.get_detail(problem_id, user, bypass_visibility=bypass_visibility))

    async def resolve_content(self, problem: Problem) -> Problem:
        """内容源解析：题目二元化后无壳行，problem 即真实题，直接返回。"""
        return problem

    async def create_summary(self, user: object, body: ProblemCreate) -> ProblemSummary:
        return await self._to_summary(await self.create(user, body))

    async def update_summary(
        self, user: object, problem_id: uuid.UUID, body: ProblemUpdate
    ) -> ProblemSummary:
        return await self._to_summary(await self.update(user, problem_id, body))

    async def apply_cases_summary(self, user: object, problem_id: uuid.UUID) -> ProblemSummary:
        return await self._to_summary(await self.apply_pending_cases(user, problem_id))

    async def publish_summary(self, user: object, problem_id: uuid.UUID) -> ProblemSummary:
        return await self._to_summary(await self.publish(user, problem_id))

    async def archive_summary(self, user: object, problem_id: uuid.UUID) -> ProblemSummary:
        return await self._to_summary(await self.archive(user, problem_id))
    async def _sync_tags(self, problem_id: uuid.UUID, tag_names: list[str]) -> None:
        """全量替换题目标签：IN 批查 + 批量建关系（避免逐标签两次往返）。"""
        await self.tags.delete_relations(problem_id)
        by_name = {t.name: t for t in await self.tags.list_by_names(tag_names)}
        for name in tag_names:
            tag = by_name.get(name)
            if tag is None or tag.status != TagStatus.ACTIVE:
                raise APIError(PARAM_FORMAT_INVALID, f"标签不存在或已归档：{name}", 400)
        await self.tags.add_relations(problem_id, [by_name[name].id for name in tag_names])
