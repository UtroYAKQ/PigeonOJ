"""题库域服务：题目生命周期、标签、验题、测试点管理。"""
from __future__ import annotations

import asyncio
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from types import SimpleNamespace

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import (
    CaseStatus,
    ProblemScope,
    ProblemStatus,
    OrgStatus,
    ProblemVisibility,
    RoleCode,
    SubmissionStatus,
    SubmitType,
    TagStatus,
    VerificationStatus,
)
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    PARAM_FORMAT_INVALID,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
    SYSTEM_UPSTREAM_FAILURE,
)
from app.core.redis import (
    VERIFY_INVITE_KEY_PREFIX,
    VERIFY_INVITE_PROBLEM_PREFIX,
    get_redis,
    redis_delete,
    redis_get,
    redis_get_model,
    redis_set,
    redis_set_model,
)
from app.core.storage import get_storage
from app.core.dependency import is_admin

from app.services.ports import OrgRolePort
from app.services.roles import RoleService
from app.models.problem import (
    Problem,
    ProblemCounter,
    ProblemVerification,
    TestCase,
)
from app.models.judge import Submission
from app.models.org import Organization

from app.repositories.problem import (
    BookmarkRepository,
    ProblemRepository,
    TagRepository,
    VerificationRepository,
)
from app.repositories.judge import TestCaseRepository
from app.schemas.problem import (
    ProblemCreate,
    ProblemDetail,
    ProblemQuery,
    ProblemSummary,
    ProblemUpdate,
    SampleOut,
    SamplesUpdate,
    SpjOut,
    SpjUpdate,
    TagPublic,
    TestCaseListOut,
    TestCaseOut,
    TestCasesOut,
    TestCasesPatch,
    TestCasesUpdate,
    VerificationInitOut,
    VerificationInviteLink,
    VerificationInviteOut,
)
from app.utils.datetime import utcnow

logger = logging.getLogger(__name__)

# 测试点内容回读对象存储的并发上限（judge.py 逐点输出拉取同款策略）
_CASE_FETCH_CONCURRENCY = 8


class VerifyInvitePayload(BaseModel):
    """验题邀请链接 Redis 载荷（verify_invite:<token>）。"""

    problem_id: str


def _uuid_list(raw: list | None) -> list[uuid.UUID]:
    """JSONB id 引用列表 → UUID 列表（NULL / 空数组 → 空列表）。"""
    return [uuid.UUID(str(v)) for v in raw] if raw else []


def derive_case_status(problem: Problem) -> str:
    """case_status 缓存值：由两集合与已验标记推导
    。"""
    if problem.pending_case_ids is None:
        return CaseStatus.OK if problem.active_case_ids else CaseStatus.EMPTY
    if getattr(problem, "pending_verified", False):
        return CaseStatus.VERIFIED
    return CaseStatus.TO_VERIFY if not problem.active_case_ids else CaseStatus.TO_REVERIFY


def staged_target(problem: Problem) -> tuple[list[uuid.UUID], bool]:
    """编辑视图目标状态：暂存集优先，否则生效集。返回 (ids, staged)。"""
    if problem.pending_case_ids is not None:
        return _uuid_list(problem.pending_case_ids), True
    return _uuid_list(problem.active_case_ids), False


def judged_case_ids(problem: Problem, *, verify: bool) -> list[uuid.UUID]:
    """判定集：验题提交按暂存集判（先试新点，NULL 退化生效集）；
    练习 / 比赛恒用生效集——未验证的暂存改动绝不影响正常判题。"""
    if verify and problem.pending_case_ids is not None:
        return _uuid_list(problem.pending_case_ids)
    return _uuid_list(problem.active_case_ids)


def judged_spj_key(problem: Problem, *, verify: bool = False) -> str | None:
    """判定集特判程序对象 key（docs/contracts.md §10.6）：

    验题提交按暂存判（暂存 '' = 移除 → None），练习 / 比赛恒用生效集。
    """
    if verify and problem.pending_spj_oss_id is not None:
        return problem.pending_spj_oss_id or None
    return problem.spj_oss_id or None


async def list_active_cases(db: AsyncSession, problem: Problem) -> list[TestCase]:
    """生效集行（判题唯一数据来源），按集合顺序。"""
    return await TestCaseRepository(db).list_by_ids(problem.id, _uuid_list(problem.active_case_ids))


async def list_judged_cases(db: AsyncSession, problem: Problem, *, verify: bool = False) -> list[TestCase]:
    """判定集行（verify=True 时为暂存集退化生效集，否则生效集）。"""
    return await TestCaseRepository(db).list_by_ids(problem.id, judged_case_ids(problem, verify=verify))


def needs_reverification(problem: Problem) -> bool:
    """重验精确判定：存在暂存改动（测试点 / 特判程序），或样例晚于最近验题通过时间。"""
    if problem.verified_at is None:
        return True
    if problem.pending_case_ids is not None:
        return True
    if getattr(problem, "pending_spj_oss_id", None) is not None:
        return True
    return bool(
        problem.samples_updated_at and problem.samples_updated_at > problem.verified_at
    )


async def bump_counters(db: AsyncSession, problem_id: uuid.UUID, *, accepted: bool) -> None:
    """判题终态回写通过率计数（problem_counters upsert 原子累加，docs/contracts.md §10）。

    统计口径由调用方保证：verify 提交与 system_error 不进入本函数。
    SQL 细节见 ProblemRepository.bump_counters。
    """
    await ProblemRepository(db).bump_counters(problem_id, accepted=accepted)


@dataclass(frozen=True)
class ProblemDetailData:
    """题目详情装配结果：get_detail → 路由 _detail 的进程内传输结构。"""

    problem: Problem
    samples: list[SampleOut]
    tags: list[TagPublic]
    can_manage: bool
    needs_reverification: bool
    # 通过率计数（problem_counters，无记录按 0）
    submission_count: int = 0
    accepted_count: int = 0
    # 内容源（团队薄引用题 = 源题；其余情况与 problem 相同，None 视为同体）
    content: Problem | None = None


# 持有清理任务引用，防止 fire-and-forget 任务被 GC 中途回收
_cleanup_tasks: set[asyncio.Task] = set()


def schedule_object_cleanup(stale_keys: list[str]) -> None:
    """事务提交后异步清理 MinIO 旧对象（fire-and-forget，docs/contracts.md §7）。"""
    if not stale_keys:
        return

    async def _cleanup(keys: list[str]) -> None:
        storage = get_storage()
        for key in keys:
            try:
                await storage.delete(key)
            except Exception:
                logger.exception("MinIO object cleanup failed: key=%s", key)

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    task = loop.create_task(_cleanup(stale_keys))
    _cleanup_tasks.add(task)
    task.add_done_callback(_cleanup_tasks.discard)


class ProblemService:
    def __init__(self, db: AsyncSession, *, org_roles: OrgRolePort | None = None) -> None:
        self.db = db
        self.problems = ProblemRepository(db)
        self.tags = TagRepository(db)
        self.verifications = VerificationRepository(db)
        self.test_cases = TestCaseRepository(db)
        self._org_roles = org_roles or RoleService(db)
        self.bookmarks = BookmarkRepository(db)

    async def list_published(
        self, query: ProblemQuery, viewer: object | None = None,
    ) -> tuple[list[Problem], int]:
        viewer_id = getattr(viewer, "id", None)
        # scope=mine 全量视图仅 admin；其余用户见所在组织的组织题聚合 ∪ 本人创建的存量题
        see_all = viewer is not None and await is_admin(self.db, viewer)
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

    async def list_bookmarks_page(
        self,
        user: object,
        *,
        keyword: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[ProblemSummary], int]:
        """个人中心「错题本」列表：仅返回当前账号仍可见（未归档、有权访问）的收藏题。

        可见性口径与题库详情一致：admin 全见；普通用户见 public / 本人创建 /
        所在组织的组织题。收藏不复制题面，摘要回源并补计数 / 作答状态 / 标签。
        """
        user_id = getattr(user, "id", None)
        if user_id is None:
            return [], 0
        see_all = await is_admin(self.db, user)
        org_ids: list[uuid.UUID] = []
        if not see_all:
            org_ids = await self._org_roles.org_ids_with_roles(
                user_id, {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER}
            )
        rows = await self.bookmarks.list_with_problem(user_id)
        kw = (keyword or "").strip().lower()
        visible: list[Problem] = []
        for problem, _created in rows:
            if problem.status != ProblemStatus.PUBLISHED:
                continue
            if not self._bookmark_viewable(problem, user_id, see_all, org_ids):
                continue
            if kw and kw not in (problem.title or "").lower():
                continue
            visible.append(problem)
        total = len(visible)
        start = (page - 1) * page_size
        slice_rows = visible[start : start + page_size]
        items = [ProblemSummary.model_validate(problem) for problem in slice_rows]
        await self.attach_counters(items)
        await self.attach_solve_status(items, user)
        await self.attach_tags(items)
        return items, total

    @staticmethod
    def _bookmark_viewable(
        problem: Problem,
        user_id: uuid.UUID,
        see_all: bool,
        org_ids: list[uuid.UUID],
    ) -> bool:
        if see_all:
            return True
        if problem.visibility == ProblemVisibility.PUBLIC:
            return True
        if problem.owner_id == user_id:
            return True
        return problem.org_id is not None and problem.org_id in org_ids

    async def get_bookmark_status(self, user: object | None, problem_id: uuid.UUID) -> bool:
        user_id = getattr(user, "id", None)
        if user_id is None:
            return False
        return await self.bookmarks.exists(user_id, problem_id)

    async def add_bookmark(self, user: object, problem_id: uuid.UUID) -> None:
        """收藏到错题本：先过题目可见性门（不可见 403 / 不存在 404），再幂等写入。"""
        await self.get_detail(problem_id, user)
        await self.bookmarks.add(user.id, problem_id)

    async def remove_bookmark(self, user: object, problem_id: uuid.UUID) -> None:
        user_id = getattr(user, "id", None)
        if user_id is None:
            return
        await self.bookmarks.remove(user_id, problem_id)

    async def can_manage_org(self, user: object | None, org_id: uuid.UUID) -> bool:
        """组织题可见性门：站点 admin 或该组织成员（org_admin / org_member）。

        团队管理者若不隶属该组织，同样返回 False（不可见、不可引用组织题）。
        """
        if user is None:
            return False
        if await is_admin(self.db, user):
            return True
        codes = set(await self._org_roles.org_role_codes(user.id, org_id))
        return bool({RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER} & codes)

    async def get_org_problem_detail(
        self, org_id: uuid.UUID, problem_id: uuid.UUID, user: object | None
    ) -> ProblemDetail:
        """组织题目详情（组织上下文统一入口）：归属校验（题目属于该组织题库）后
        复用题库详情装配（组织成员经 can_manage 全量读写）。"""
        problem = await self.problems.get_by_id(problem_id)
        if problem is None or problem.org_id != org_id:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该组织题库中", 404)
        return to_problem_detail(await self.get_detail(problem_id, user))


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

    async def _to_summary(self, problem: Problem, *, with_tags: bool = True) -> ProblemSummary:
        """题目写操作统一返回装配：摘要 + 通过率计数 + 标签。"""
        summary = ProblemSummary.model_validate(problem)
        await self.attach_counters([summary])
        if with_tags:
            await self.attach_tags([summary])
        return summary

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

    async def patch_cases_view(
        self, user: object, problem_id: uuid.UUID, body: TestCasesPatch
    ) -> TestCasesOut:
        """增量更新测试点并回读目标状态（路由层不再直读 service.problems）。"""
        await self.patch_cases(user, problem_id, body)
        problem = await self.problems.get_by_id(problem_id)
        cases = await self.list_cases_view(problem) if problem else []
        return TestCasesOut(cases=cases)

    async def create(self, user: object, body: ProblemCreate, *, org_id: uuid.UUID | None = None) -> Problem:
        """创建题目。全站题（org_id 为空）：仅站点 admin（tutor 已下线，公开内容收归 admin）；
        组织题（org_id 非空）：org_member 门，visibility 恒 org_visible，owner_id 为创建人署名。
        团队直建已移除——团队题目只来自引用（薄引用壳行，docs/contracts.md §6）。"""
        if org_id is not None:
            org = await self.db.get(Organization, org_id)
            if org is None or org.status != OrgStatus.ACTIVE:
                raise APIError(RESOURCE_NOT_FOUND, "组织不存在", 404)
            codes = set(await self._org_roles.org_role_codes(user.id, org_id))
            if not ({RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER} & codes) and not await is_admin(self.db, user):
                raise APIError(AUTH_FORBIDDEN, "无权限在该组织创建题目", 403)

            visibility: str = ProblemVisibility.ORG_VISIBLE
        else:
            if not await is_admin(self.db, user):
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

    async def resolve_content(self, problem: Problem) -> Problem:
        """内容源解析：题目二元化后无壳行，problem 即真实题，直接返回。"""
        return problem

    async def get_detail(
        self, problem_id: uuid.UUID, user: object | None, *,
        bypass_visibility: bool = False, bypass_org_gate: bool = False
    ) -> ProblemDetailData:
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        can_manage = user is not None and await _can_manage(self.db, user, problem, org_roles=self._org_roles)

        if not can_manage and problem.status != ProblemStatus.PUBLISHED:
            raise APIError(AUTH_FORBIDDEN, "无权限", 403)
        if problem.org_id is not None and not can_manage and not bypass_org_gate:
            # 组织题严格封闭：仅组织成员（can_manage=true）与站点 admin 可见。
            # 团队上下文（引用即授权）经 bypass_org_gate 放行团队成员读取组织题（docs/contracts.md §5/§6）。
            raise APIError(AUTH_FORBIDDEN, "无权限", 403)
        # 私有题仅创建者 / admin 可见（docs/contracts.md §3.2）；
        # 题单 / 比赛等引用上下文经各自门控（题单可见 + 归属 / 比赛可见窗口）传入
        # bypass_visibility=True，题库裸路径（直访 / 交题 / 自测）一律严格校验。
        elif (
            not bypass_visibility
            and not can_manage
            and problem.visibility != ProblemVisibility.PUBLIC
        ):
            raise APIError(AUTH_FORBIDDEN, "无权限", 403)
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
        )

    async def get_cases_managed(self, user: object, problem_id: uuid.UUID) -> TestCaseListOut:
        """测试点列表（独立管理端点）：仅题目管理者（admin 或创建者）可读。

        详情响应一律不携带测试点（docs/contracts.md §3.1），
        编辑器经本端点回读目标状态（暂存优先）。
        """
        problem = await self._require_manage(user, problem_id)
        cases = await self.list_cases_view(problem)
        ids, _staged = staged_target(problem)
        updated_at = await self.test_cases.max_updated_at(problem_id, ids)
        return TestCaseListOut(cases=cases, updated_at=updated_at)

    async def get_spj_managed(self, user: object, problem_id: uuid.UUID) -> SpjOut:
        """特判程序目标状态回读（暂存优先；docs/contracts.md §7.5）。

        仅题目管理者可读；暂存 ''（暂存移除）与无特判程序同样返回 code=None。
        """
        problem = await self._require_manage(user, problem_id)
        staged = problem.pending_spj_oss_id is not None
        key = problem.pending_spj_oss_id if staged else problem.spj_oss_id
        code = None
        if key:
            raw, _ = await get_storage().get_bytes(key)
            code = raw.decode("utf-8", errors="replace")
        return SpjOut(code=code, staged=staged)

    async def _require_editable(self, user: object, problem_id: uuid.UUID, *, action: str) -> Problem:
        """管理权 + 归档守卫：「归档题目不可{action}」为编辑类操作统一前置。"""
        problem = await self._require_manage(user, problem_id)
        if problem.status == ProblemStatus.ARCHIVED:
            raise APIError(RESOURCE_STATE_CONFLICT, f"归档题目不可{action}", 409)
        return problem

    async def replace_spj(self, user: object, problem_id: uuid.UUID, body: SpjUpdate) -> None:
        """设置 / 覆盖**暂存**特判程序（生效集不动，验题通过后随 apply 晋升）。"""
        problem = await self._require_editable(user, problem_id, action="编辑特判程序")
        try:
            storage = get_storage()
        except OSError as exc:
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "对象存储服务未配置或不可用", 502) from exc
        key = f"problems/{problem_id}/spj/{uuid.uuid4()}/code"
        try:
            await storage.put_bytes(key, body.code.encode("utf-8"), "text/x-c++src; charset=utf-8")
        except Exception as exc:
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "特判程序上传失败", 502) from exc
        stale = [k for k in (problem.pending_spj_oss_id,) if k and k != key]
        problem.pending_spj_oss_id = key
        problem.pending_verified = False  # 任何新的暂存写入都会使「已验」标记失效
        problem.updated_at = utcnow()
        await self.db.flush()
        schedule_object_cleanup(stale)

    async def remove_spj(self, user: object, problem_id: uuid.UUID) -> None:
        """暂存移除特判程序（写 pending_spj_oss_id=''，apply 晋升后生效集置 NULL）。"""
        problem = await self._require_editable(user, problem_id, action="编辑特判程序")
        if problem.spj_oss_id is None and problem.pending_spj_oss_id is None:
            raise APIError(RESOURCE_STATE_CONFLICT, "题目未配置特判程序", 409)
        if problem.pending_spj_oss_id == "":
            return  # 已处于暂存移除状态（幂等）
        stale = [k for k in (problem.pending_spj_oss_id,) if k]
        problem.pending_spj_oss_id = ""
        problem.pending_verified = False  # 任何新的暂存写入都会使「已验」标记失效
        problem.updated_at = utcnow()
        await self.db.flush()
        schedule_object_cleanup(stale)

    async def get_detail_view(
        self, problem_id: uuid.UUID, user: object | None, *, bypass_visibility: bool = False
    ) -> ProblemDetail:
        """路由侧装配：详情聚合 + 契约模型转换一步到位。

        路由层经 app/api/deps.py 注入本服务后无需再引用模块级装配函数。
        """
        return to_problem_detail(await self.get_detail(problem_id, user, bypass_visibility=bypass_visibility))

    async def on_submission_finalized(self, submission: Submission, status: str) -> None:
        """判题终态回写端口：通过率计数 + 验题状态机推进（judge 上下文唯一入口）。

        - 验题提交：无论终态如何都推进验题状态机（system_error 视为未通过）
        - 练习/比赛提交：回写通过率计数；verify（非真实作答）与 system_error（平台故障）不计入
          （docs/contracts.md §10.13）
        """
        if submission.submit_type == SubmitType.VERIFY:
            if submission.verification_id:
                await complete_verification(
                    self.db,
                    submission.verification_id,
                    passed=status == SubmissionStatus.ACCEPTED,
                    verifier_id=submission.user_id,
                )
            return
        if status == SubmissionStatus.SYSTEM_ERROR:
            return
        await bump_counters(
            self.db, submission.problem_id, accepted=status == SubmissionStatus.ACCEPTED
        )

    @staticmethod
    def _samples_view(problem: Problem) -> list[SampleOut]:
        """problems.samples JSONB → 展示结构（name 按序派生，不暴露内部 id）。"""
        return [
            SampleOut(
                name=f"sample{index}",
                input=item.get("input") or "",
                output=item.get("output") or "",
                explanation=item.get("explanation") or "",
            )
            for index, item in enumerate(problem.samples or [], start=1)
            if isinstance(item, dict)
        ]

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

    async def replace_cases(self, user: object, problem_id: uuid.UUID, body: TestCasesUpdate) -> None:
        """全量替换**暂存集**（PUT 语义；生效集不动，验题通过后晋升）。"""
        problem = await self._require_editable(user, problem_id, action="编辑测试点")
        try:
            storage = get_storage()
        except OSError as exc:
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "对象存储服务未配置或不可用", 502) from exc
        created: list[TestCase] = []
        uploaded_keys: list[str] = []
        try:
            for idx, item in enumerate(body.cases):
                if not item.input and not item.expected_output:
                    raise APIError(PARAM_FORMAT_INVALID, "测试点输入和输出不能为空", 400)
                input_key = f"problems/{problem_id}/cases/{uuid.uuid4()}/input"
                output_key = f"problems/{problem_id}/cases/{uuid.uuid4()}/output"
                await storage.put_bytes(input_key, (item.input or "").encode("utf-8"), "text/plain; charset=utf-8")
                uploaded_keys.append(input_key)
                await storage.put_bytes(output_key, (item.expected_output or "").encode("utf-8"), "text/plain; charset=utf-8")
                uploaded_keys.append(output_key)
                created.append(TestCase(
                    problem_id=problem_id,
                    name=item.name or str(idx + 1),
                    input_oss_id=input_key,
                    expected_output_oss_id=output_key,
                    sort_order=item.sort_order or idx + 1,
                ))
        except Exception as exc:
            await _discard_uploaded(storage, uploaded_keys)
            if isinstance(exc, APIError):
                raise
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "测试点上传失败", 502) from exc
        # 行不可变：旧行退役留档（历史判题结果外键恒有效），目标状态整体写入暂存集
        await self.problems.add_test_cases(created)
        problem.pending_case_ids = [str(row.id) for row in created]
        problem.pending_verified = False  # 任何新的暂存写入都会使「已验」标记失效
        problem.case_status = derive_case_status(problem)
        problem.cases_revision += 1
        await self.db.flush()

    async def list_cases_view(self, problem: Problem) -> list[TestCaseOut]:
        """管理角色编辑用：目标状态（暂存优先）回读内容，附 staged 标记。"""
        ids, staged = staged_target(problem)
        rows = await self.test_cases.list_by_ids(problem.id, ids)
        return await self._cases_out(problem.id, rows, staged=staged)

    async def _cases_out(
        self, problem_id: uuid.UUID, rows: list[TestCase], *, staged: bool,
    ) -> list[TestCaseOut]:
        """回读测试点内容；对象存储往返并发化（每测试点 2 次，串行随点数线性恶化）。"""
        storage = get_storage()
        sem = asyncio.Semaphore(_CASE_FETCH_CONCURRENCY)

        async def _fetch(oss_id: str | None) -> str | None:
            if not oss_id:
                return None
            async with sem:
                raw, _ = await storage.get_bytes(oss_id)
            return raw.decode("utf-8", errors="replace")

        out: list[TestCaseOut] = []
        for tc in rows:
            input_text, expected_text = await asyncio.gather(
                _fetch(tc.input_oss_id), _fetch(tc.expected_output_oss_id)
            )
            out.append(TestCaseOut(
                id=str(tc.id),
                name=tc.name,
                sort_order=tc.sort_order,
                input=input_text,
                expected_output=expected_text,
                staged=staged,
            ))
        return out

    async def patch_cases(self, user: object, problem_id: uuid.UUID, body: TestCasesPatch) -> None:
        """增量更新**暂存集**（PATCH /problems/{id}/test-cases）：只改动提交的行。

        行不可变版本化：对既有点的任何有效变更生成新行（origin_id 指回原行），
        未改动点在目标状态中沿用原 id；delete_ids 表示目标状态中不含该点。
        生效集在晋升前不受影响。

        - upserts 带 id：改名 / 调序 / 换内容。input / expected_output 缺省或 null = 保持
          不变；传字符串则整体替换该侧内容，空字符串 = 显式清空（写入空对象），
          
        - upserts 不带 id：新增（输入输出不能全空；两侧同时显式置空同样拒绝）
        - 至少保留一个测试点：目标状态不允许为空（生效集非空后永不为空的不变式）
        """
        problem = await self._require_editable(user, problem_id, action="编辑测试点")
        if not body.upserts and not body.delete_ids:
            return  # 空 PATCH：不触碰任何集合状态

        base_ids, _staged = staged_target(problem)
        base_set = set(base_ids)
        rows_by_id = {tc.id: tc for tc in await self.test_cases.list_by_problem(problem_id)}
        upsert_ids = [item.id for item in body.upserts if item.id is not None]
        if len(upsert_ids) != len(set(upsert_ids)):
            raise APIError(PARAM_FORMAT_INVALID, "同一测试点被重复更新", 400)
        overlap = set(upsert_ids) & set(body.delete_ids)
        if overlap:
            raise APIError(PARAM_FORMAT_INVALID, "测试点不能同时更新和删除", 400)
        unknown = [cid for cid in upsert_ids + list(body.delete_ids) if cid not in base_set]
        if unknown:
            raise APIError(RESOURCE_NOT_FOUND, "测试点不存在", 404)
        try:
            storage = get_storage()
        except OSError as exc:
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "对象存储服务未配置或不可用", 502) from exc

        uploaded_keys: list[str] = []

        async def _upload(kind: str, content: str) -> str:
            key = f"problems/{problem_id}/cases/{uuid.uuid4()}/{'input' if kind == 'input' else 'output'}"
            await storage.put_bytes(key, content.encode("utf-8"), "text/plain; charset=utf-8")
            uploaded_keys.append(key)
            return key

        async def _resolve_side(row: TestCase, field: str, content: str | None) -> str:
            """None=沿用原引用；与存储内容一致则复用（避免无谓新版本）；否则上传新对象。"""
            oss_field = "input_oss_id" if field == "input" else "expected_output_oss_id"
            current_key = getattr(row, oss_field)
            if content is None:
                return current_key
            raw, _ = await storage.get_bytes(current_key)
            if raw.decode("utf-8", errors="replace") == content:
                return current_key
            return await _upload(field, content)

        # 目标序列：(位置键, id)。未触碰成员保持其在目标视图中的相对位置；
        # 被 upsert 触碰的成员 / 新增行使用提交的 sort_order（前端按全列表下标下发，允许空洞）
        entries: list[tuple[int, uuid.UUID]] = []
        sort_overrides: dict[uuid.UUID, int] = {
            item.id: item.sort_order for item in body.upserts if item.id is not None and item.sort_order
        }
        deleted = set(body.delete_ids)

        try:
            id_map: dict[uuid.UUID, uuid.UUID] = {}
            brand_new: list[tuple[int, uuid.UUID]] = []
            for index, item in enumerate(body.upserts):
                if item.id is None:
                    new_input = item.input or ""
                    new_output = item.expected_output or ""
                    if not new_input.strip() and not new_output.strip():
                        raise APIError(PARAM_FORMAT_INVALID, "测试点输入和输出不能为空", 400)
                    row = TestCase(
                        problem_id=problem_id,
                        name=item.name or str(index + 1),
                        input_oss_id=await _upload("input", new_input),
                        expected_output_oss_id=await _upload("output", new_output),
                        origin_id=None,
                        sort_order=item.sort_order or index + 1,
                    )
                    self.db.add(row)
                    await self.db.flush()
                    brand_new.append((item.sort_order or index + 1, row.id))
                    continue
                row = rows_by_id[item.id]
                provided = {
                    field: getattr(item, field)
                    for field in ("input", "expected_output")
                    if getattr(item, field) is not None
                }
                if len(provided) == 2 and all(not value.strip() for value in provided.values()):
                    raise APIError(PARAM_FORMAT_INVALID, "测试点输入和输出不能同时为空", 400)
                new_input_key = await _resolve_side(row, "input", item.input)
                new_output_key = await _resolve_side(row, "expected_output", item.expected_output)
                new_name = item.name if item.name is not None else row.name
                changed = (
                    new_input_key != row.input_oss_id
                    or new_output_key != row.expected_output_oss_id
                    or new_name != row.name
                )
                if changed:
                    # 行不可变：生成新版本行，origin_id 指回原行；原行退役留档（外键恒有效）
                    new_row = TestCase(
                        problem_id=problem_id,
                        origin_id=row.id,
                        name=new_name,
                        input_oss_id=new_input_key,
                        expected_output_oss_id=new_output_key,
                        sort_order=row.sort_order,
                    )
                    self.db.add(new_row)
                    await self.db.flush()
                    id_map[item.id] = new_row.id

            position_of = {cid: idx + 1 for idx, cid in enumerate(base_ids)}
            for cid in base_ids:
                if cid in deleted:
                    continue
                key = sort_overrides.get(cid) or position_of[cid]
                entries.append((key, id_map.get(cid, cid)))
            entries.extend(brand_new)
            entries.sort(key=lambda pair: pair[0])
            target = [cid for _, cid in entries]
            if not target:
                # 目标状态为空 = 删除全部测试点：违反「生效集非空后永不为空」不变式
                raise APIError(PARAM_FORMAT_INVALID, "至少保留一个测试点", 400)
            problem.pending_case_ids = [str(cid) for cid in target]
            problem.pending_verified = False  # 任何新的暂存写入都会使「已验」标记失效
            problem.case_status = derive_case_status(problem)
            problem.cases_revision += 1
            await self.db.flush()
        except Exception as exc:
            await _discard_uploaded(storage, uploaded_keys)
            if isinstance(exc, APIError):
                raise
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "测试点上传失败", 502) from exc

    async def apply_pending_cases(self, user: object, problem_id: uuid.UUID) -> Problem:
        """显式生效（点「保存」才晋升）：把已通过验题的暂存改动晋升为生效集。

        测试点与特判程序一并晋升（docs/contracts.md §7.5）。
        前置：存在暂存改动且已打「已验待生效」标记；任何新的暂存写入都会清除标记。
        """
        problem = await self._require_editable(user, problem_id, action="应用测试点")
        if problem.pending_case_ids is None and problem.pending_spj_oss_id is None:
            raise APIError(RESOURCE_STATE_CONFLICT, "没有待生效的改动", 409)
        if not problem.pending_verified:
            raise APIError(RESOURCE_STATE_CONFLICT, "暂存改动尚未通过验题，不能生效", 409)
        if problem.pending_case_ids is not None:
            problem.active_case_ids = problem.pending_case_ids
            problem.pending_case_ids = None
        pending_spj = problem.pending_spj_oss_id
        if pending_spj is not None:
            # '' = 暂存移除特判程序（生效置 NULL）；非空 key = 暂存覆盖
            stale = [k for k in (problem.spj_oss_id,) if k and k != (pending_spj or None)]
            problem.spj_oss_id = pending_spj or None
            problem.pending_spj_oss_id = None
            schedule_object_cleanup(stale)
        problem.pending_verified = False
        problem.case_status = derive_case_status(problem)
        problem.cases_revision += 1
        await self.db.flush()
        return problem

    async def replace_samples(self, user: object, problem_id: uuid.UUID, body: SamplesUpdate) -> None:
        problem = await self._require_editable(user, problem_id, action="编辑样例")
        # explanation 仅在非空时落键（JSONB 存量格式保持 {"input", "output"} 干净）
        problem.samples = [
            {
                "input": s.input,
                "output": s.output,
                **({"explanation": s.explanation} if s.explanation else {}),
            }
            for s in body.samples
        ]
        problem.samples_updated_at = utcnow()
        problem.updated_at = utcnow()
        await self.db.flush()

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

    async def _load_invite(self, problem_id: uuid.UUID) -> VerificationInviteLink | None:
        """返回题目当前有效的验题邀请链接（基于 Redis 反向索引）；无或已失效返回 None。"""
        token = await redis_get(f"{VERIFY_INVITE_PROBLEM_PREFIX}{problem_id}")
        if not token:
            return None
        payload = await redis_get_model(f"{VERIFY_INVITE_KEY_PREFIX}{token}", VerifyInvitePayload)
        if payload is None:
            return None
        remaining = await get_redis().ttl(f"{VERIFY_INVITE_KEY_PREFIX}{token}")
        if not isinstance(remaining, int) or remaining <= 0:
            return None
        return VerificationInviteLink(token=token, expires_at=utcnow() + timedelta(seconds=remaining))

    async def get_verification_invite(self, user: object, problem_id: uuid.UUID) -> VerificationInviteLink | None:
        """查询题目当前有效的验题邀请链接（含权限校验）；无或已失效返回 None。"""
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        if not await _can_manage(self.db, user, problem, org_roles=self._org_roles):
            raise APIError(AUTH_FORBIDDEN, "无权限", 403)
        return await self._load_invite(problem_id)

    async def authorize_verify_submission(
        self, user: object, problem_id: uuid.UUID, invite_token: str | None
    ) -> None:
        """验题提交鉴权：持有效邀请链接（bearer）或具备题目管理权限，二者其一。

        链接不绑定具体验题人——发给谁由出题人负责；无链接时只允许
        出题人 / 组织管理员 / 系统管理员自行验题。
        """
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        token = (invite_token or "").strip()
        if token:
            key = f"{VERIFY_INVITE_KEY_PREFIX}{token}"
            payload = await redis_get_model(key, VerifyInvitePayload)
            if payload is None or payload.problem_id != str(problem_id):
                raise APIError(AUTH_FORBIDDEN, "邀请链接无效或已过期", 403)
            remaining = await get_redis().ttl(key)
            if remaining is not None and remaining < 0:
                raise APIError(AUTH_FORBIDDEN, "邀请链接无效或已过期", 403)
            return
        if not await _can_manage(self.db, user, problem, org_roles=self._org_roles):
            raise APIError(AUTH_FORBIDDEN, "无权限提交验题", 403)

    async def init_verification(self, user: object, problem_id: uuid.UUID, invite_expires_hours: int | None) -> VerificationInitOut:
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        if not await _can_manage(self.db, user, problem, org_roles=self._org_roles):
            raise APIError(AUTH_FORBIDDEN, "无权限", 403)
        pending = await self.verifications.get_pending(problem_id)

        # 自行验题：复用进行中的验题记录（若有），否则新建空白记录
        if invite_expires_hours is None:
            if pending is None:
                pending = await self.verifications.create(ProblemVerification(problem_id=problem_id))
            return VerificationInitOut(verification_id=str(pending.id), invite=None)

        # 生成邀请链接：若已有有效链接，直接复用，避免重复创建
        existing = await self._load_invite(problem_id)
        if existing is not None:
            if pending is None:
                pending = await self.verifications.create(ProblemVerification(problem_id=problem_id))
            return VerificationInitOut(verification_id=str(pending.id), invite=existing)

        token = secrets.token_urlsafe(32)[:64]
        ttl_seconds = int(invite_expires_hours * 3600)
        await redis_set_model(
            f"{VERIFY_INVITE_KEY_PREFIX}{token}",
            VerifyInvitePayload(problem_id=str(problem_id)),
            ttl_seconds=ttl_seconds,
        )
        await redis_set(
            f"{VERIFY_INVITE_PROBLEM_PREFIX}{problem_id}",
            token,
            ttl_seconds=ttl_seconds,
        )
        if pending is None:
            pending = await self.verifications.create(ProblemVerification(problem_id=problem_id))
        invite = VerificationInviteLink(token=token, expires_at=utcnow() + timedelta(seconds=ttl_seconds))
        return VerificationInitOut(verification_id=str(pending.id), invite=invite)

    async def resolve_invite(self, token: str) -> VerificationInviteOut:
        """解析验题邀请链接（数据源 Redis；返回题面与样例，不含正式测试点内容与题解）。"""
        payload = await redis_get_model(f"{VERIFY_INVITE_KEY_PREFIX}{token}", VerifyInvitePayload)
        if payload is None:
            raise APIError(RESOURCE_NOT_FOUND, "邀请链接无效", 404)
        try:
            problem_id = uuid.UUID(payload.problem_id)
        except ValueError as exc:
            raise APIError(RESOURCE_NOT_FOUND, "邀请链接无效", 404) from exc
        remaining = await get_redis().ttl(f"{VERIFY_INVITE_KEY_PREFIX}{token}")
        if remaining is not None and remaining < 0:
            raise APIError(RESOURCE_STATE_CONFLICT, "邀请链接已失效", 409)
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        tags = await self.verifications.tags_for(problem.id)
        return VerificationInviteOut(
            problem_id=str(problem.id),
            problem_title=problem.title,
            expires_at=utcnow() + timedelta(seconds=remaining)
            if isinstance(remaining, int) and remaining > 0
            else None,
            background=problem.background,
            description=problem.description,
            input_description=problem.input_description,
            output_description=problem.output_description,
            note=problem.note,
            tags=[TagPublic.model_validate(t) for t in tags],
            time_limit_ms=problem.time_limit_ms,
            memory_limit_mb=problem.memory_limit_mb,
            samples=self._samples_view(problem),
        )

    async def _sync_tags(self, problem_id: uuid.UUID, tag_names: list[str]) -> None:
        """全量替换题目标签：IN 批查 + 批量建关系（避免逐标签两次往返）。"""
        await self.tags.delete_relations(problem_id)
        by_name = {t.name: t for t in await self.tags.list_by_names(tag_names)}
        for name in tag_names:
            tag = by_name.get(name)
            if tag is None or tag.status != TagStatus.ACTIVE:
                raise APIError(PARAM_FORMAT_INVALID, f"标签不存在或已归档：{name}", 400)
        await self.tags.add_relations(problem_id, [by_name[name].id for name in tag_names])

    async def _require_manage(self, user: object, problem_id: uuid.UUID) -> Problem:
        problem = await self.problems.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)

        if not await _can_manage(self.db, user, problem, org_roles=self._org_roles):
            raise APIError(AUTH_FORBIDDEN, "无权限", 403)
        return problem


async def _discard_uploaded(storage: object, keys: list[str]) -> None:
    """失败清理：尽力删除本次已上传的对象；删除失败仅忽略，不掩盖原异常。"""
    for key in keys:
        try:
            await storage.delete(key)
        except Exception:
            pass


async def _can_manage(
    db: AsyncSession,
    user: object,
    problem: Problem,
    *,
    org_roles: OrgRolePort | None = None,
) -> bool:
    """题目管理权限：admin 管理全站；组织题库按组织成员资格判定（docs/contracts.md §5，
    owner_id 仅为创建人署名、无权限语义）；其余题目按创建人判定（单一所有权模型）。"""
    if await is_admin(db, user):
        return True
    if problem.org_id is not None:
        if user is None:
            return False
        if org_roles is not None:
            org_ids = await org_roles.org_ids_with_roles(
                user.id, {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER}
            )
        else:
            org_ids = await RoleService(db).org_ids_with_roles(
                user.id, {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER}
            )
        return problem.org_id in org_ids
    return problem.owner_id == user.id


def to_problem_detail(detail: ProblemDetailData) -> ProblemDetail:
    """题目详情装配：ProblemDetailData → 响应契约（测试点 / 题解仅管理角色可见）。

    题库路由（GET /problems/{id}）与题单路由（GET /problem-sets/{id}/problems/{pid}）共用，
    保证两个入口的详情结构与可见性门控完全一致（docs/contracts.md §8.2）。

    团队薄引用题：id / 可见性 / 发布事实 / 计数取壳行，题面、时限、难度、标签、
    case_status 等取 `content`（源题实时状态）；源题归档不影响团队题作答。
    """
    problem = detail.problem
    content = detail.content or problem
    return ProblemDetail(
        id=problem.id,
        title=content.title,
        background=content.background,
        description=content.description,
        input_description=content.input_description,
        output_description=content.output_description,
        note=content.note,
        solution=content.solution if detail.can_manage else None,
        time_limit_ms=content.time_limit_ms,
        memory_limit_mb=content.memory_limit_mb,
        status=problem.status,
        visibility=problem.visibility,
        is_verified=problem.is_verified,
        verified_by=problem.verified_by,
        verified_at=problem.verified_at,
        owner_id=problem.owner_id,
        published_at=problem.published_at,
        created_at=problem.created_at,
        updated_at=content.updated_at,
        difficulty=content.difficulty,
        submission_count=detail.submission_count,
        accepted_count=detail.accepted_count,
        samples=detail.samples,
        tags=detail.tags,
        can_manage=detail.can_manage,
        needs_reverification=bool(detail.needs_reverification),
        case_status=content.case_status,
        samples_updated_at=content.samples_updated_at,
        has_spj=bool(content.spj_oss_id),
    )


async def get_problem(db: AsyncSession, problem_id: uuid.UUID) -> Problem:
    problem = await ProblemRepository(db).get_by_id(problem_id)
    if problem is None:
        raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
    return problem


async def can_manage_problem(db: AsyncSession, user: object, problem: Problem) -> bool:
    return await _can_manage(db, user, problem)


async def get_pending_verification(db: AsyncSession, problem_id: uuid.UUID) -> ProblemVerification | None:
    return await VerificationRepository(db).get_pending(problem_id)


async def attach_verification_code(
    db: AsyncSession,
    verification_id: uuid.UUID,
    user_id: uuid.UUID,
    code: str,
    language: str,
) -> Submission:
    repo = VerificationRepository(db)
    verification = await repo.get_by_id(verification_id)
    if verification is None:
        raise APIError(RESOURCE_NOT_FOUND, "验题记录不存在", 404)
    verification.code = code
    verification.language = language
    verification.verifier_id = user_id
    submission = Submission(
        user_id=user_id,
        problem_id=verification.problem_id,
        verification_id=verification_id,
        language=language,
        code=code,
        submit_type=SubmitType.VERIFY,
        status=SubmissionStatus.PENDING,
    )
    db.add(submission)
    await db.flush()
    return submission


async def complete_verification(
    db: AsyncSession,
    verification_id: uuid.UUID,
    *,
    passed: bool,
    verifier_id: uuid.UUID,
) -> None:
    repo = VerificationRepository(db)
    verification = await repo.get_by_id(verification_id)
    if verification is None:
        raise APIError(RESOURCE_NOT_FOUND, "验题记录不存在", 404)
    verification.status = VerificationStatus.PASSED if passed else VerificationStatus.FAILED
    verification.verifier_id = verifier_id
    verification.updated_at = utcnow()
    if passed:
        problem = await ProblemRepository(db).get_by_id(verification.problem_id)
        if problem is not None:
            # 验题与晋升解耦：通过仅打「已验待生效」标记，晋升由管理角色显式 apply
            
            problem.pending_verified = True
            problem.case_status = derive_case_status(problem)
            problem.verified_by = verifier_id
            problem.verified_at = utcnow()
            problem.updated_at = utcnow()
    # 验题结束（通过 / 失败）后回收邀请链接，避免悬挂失效链接
    token = await redis_get(f"{VERIFY_INVITE_PROBLEM_PREFIX}{verification.problem_id}")
    if token:
        await redis_delete(f"{VERIFY_INVITE_KEY_PREFIX}{token}")
        await redis_delete(f"{VERIFY_INVITE_PROBLEM_PREFIX}{verification.problem_id}")
    await db.flush()
