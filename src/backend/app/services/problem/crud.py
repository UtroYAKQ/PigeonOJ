from __future__ import annotations
import uuid
from app.enums import (
    ProblemStatus,
    OrgStatus,
    ProblemVisibility,

    TagStatus,
)
from app.core.exceptions import (
    APIError,
    PARAM_FORMAT_INVALID,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.access import require_org_role
from app.models.problem import (
    Problem, language_choices,
)
from app.models.org import Organization
from app.schemas.problem import (
    ProblemCreate,
    ProblemSummary,
    ProblemUpdate,
)
from app.utils.datetime import utcnow
from app.services.problem.case_state import derive_case_status


class ProblemCrudCases:


    

    async def create(self, user: object, body: ProblemCreate, *, org_id: uuid.UUID | None = None) -> Problem:
        """创建题目。全站题（org_id 为空）：仅站点 admin（tutor 已下线，公开内容收归 admin）；
        组织题（org_id 非空）：org_member 门，visibility 恒 org_visible，owner_id 为创建人署名。
        团队直建已移除——团队题目只来自引用（薄引用壳行，docs/contracts.md §6）。"""
        if org_id is not None:
            org = await self.db.get(Organization, org_id)
            if org is None or org.status != OrgStatus.ACTIVE:
                raise APIError(RESOURCE_NOT_FOUND, "组织不存在", 404)
            await require_org_role(await self._actor_for(user), org_id)

            visibility: str = ProblemVisibility.ORG_VISIBLE
        else:
            await self.require_site_admin(user)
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
            allowed_languages=body.allowed_languages,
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
        problem = await self._require_editable(user, problem_id, action="编辑", lock=body.allowed_languages is not None)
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
        scope = body.allowed_languages
        if scope is not None and scope != (problem.pending_languages or problem.allowed_languages):
            old = language_choices(problem.allowed_languages)
            new = language_choices(scope)
            if problem.active_case_ids and (
                problem.pending_languages or ("sqlite" in old) != ("sqlite" in new)
                or (old == ("sqlite",)) != (new == ("sqlite",))
            ):
                problem.pending_languages = scope
                if problem.pending_case_ids is None:
                    problem.pending_case_ids = list(problem.active_case_ids)
            else:
                problem.allowed_languages = scope
            problem.pending_sqlite_standards = None
            problem.pending_verified = False
            problem.cases_revision += 1
            problem.case_status = derive_case_status(problem)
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
        problem = await self.require_manage(user, problem_id)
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
        problem = await self.require_manage(user, problem_id)
        if problem.status == ProblemStatus.ARCHIVED:
            raise APIError(RESOURCE_STATE_CONFLICT, "题目已归档", 409)
        problem.status = ProblemStatus.ARCHIVED
        problem.updated_at = utcnow()
        await self.db.flush()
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
