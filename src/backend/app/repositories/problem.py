"""题目仓储：Problem 数据访问。"""
from __future__ import annotations
import hashlib
import uuid
from sqlalchemy import and_, false, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession
from app.access.filters import ProblemVisibilityFilter
from app.enums import (
    OrgMemberStatus, OrgStatus, RoleCode, TeamStatus, UserRoleScope,
    ProblemScope,
    ProblemStatus,
    ProblemVisibility,
    SubmissionStatus,
)
from app.models.contest import Contest, ContestProblem
from app.models.problem_set import ProblemSet, ProblemSetItem
from app.models.judge import Submission
from app.models.org import Organization, OrgMember
from app.models.user import Role, UserRole
from app.models.problem import (
    Problem,
    ProblemCounter,
    ProblemTag,
    ProblemTagRelation,

)
from app.models.team import Team, TeamProblemRef
from app.schemas.problem import ProblemQuery
from app.repositories.submission import learning_history

PROBLEM_LIST_COLUMNS = (
    Problem.id,
    Problem.title,
    Problem.time_limit_ms,
    Problem.memory_limit_mb,
    Problem.status,
    Problem.visibility,
    Problem.verified_at.is_not(None).label("is_verified"),
    Problem.verified_at,
    Problem.samples_updated_at,
    Problem.pending_case_ids,
    Problem.pending_spj_oss_id,
    Problem.difficulty,
    Problem.created_at,
)


def same_org_reference(team_id: uuid.UUID):
    """外层 Problem 已在指定团队引用；组织题必须同组织。"""
    return (
        select(TeamProblemRef.id)
        .join(Team, Team.id == TeamProblemRef.team_id)
        .where(TeamProblemRef.team_id == team_id, TeamProblemRef.problem_id == Problem.id,
               or_(Problem.org_id.is_(None), Team.org_id == Problem.org_id))
        .correlate(Problem)
        .exists()
    )


def team_org_problem(team_id, *, correlate=()):
    """A distributed organization problem must still belong to the team's active organization."""
    return and_(
        Problem.visibility == ProblemVisibility.ORG_VISIBLE,
        select(Team.id).join(Organization, Organization.id == Team.org_id)
        .where(Team.id == team_id, Team.org_id == Problem.org_id,
               Team.status == TeamStatus.ACTIVE, Organization.status == OrgStatus.ACTIVE)
        .correlate(Problem, *correlate).exists(),
    )


def team_arrangeable(team_id: uuid.UUID, viewer_id: uuid.UUID | None, *,
                     set_id: uuid.UUID | None = None, contest_id: uuid.UUID | None = None):
    """Discovery and writes share the same authority. A team role alone cannot publish org assets."""
    own_org = false()
    if viewer_id is not None:
        grant = select(UserRole.id).join(Role, Role.id == UserRole.role_id).where(UserRole.user_id == viewer_id)
        admin = grant.where(UserRole.scope == UserRoleScope.GLOBAL, UserRole.object_id.is_(None),
                            Role.code == RoleCode.ADMIN).exists()
        member = (grant.join(OrgMember, and_(OrgMember.org_id == UserRole.object_id,
                                             OrgMember.user_id == UserRole.user_id))
                  .where(UserRole.scope == UserRoleScope.ORG, UserRole.object_id == Problem.org_id,
                         Role.code.in_([RoleCode.ORG_MEMBER, RoleCode.ORG_ADMIN]),
                         OrgMember.status == OrgMemberStatus.ACTIVE).correlate(Problem).exists())
        # A manager may keep an existing assignment in its own container, but cannot
        # discover/use an unassigned org asset or reuse the assignment in another team.
        retained = false()
        if set_id is not None:
            retained = (select(ProblemSetItem.problem_id)
                        .join(ProblemSet, ProblemSet.id == ProblemSetItem.problem_set_id)
                        .where(ProblemSet.team_id == team_id, ProblemSet.id == set_id,
                               ProblemSetItem.problem_id == Problem.id).correlate(Problem).exists())
        elif contest_id is not None:
            retained = (select(ContestProblem.problem_id)
                        .join(Contest, Contest.id == ContestProblem.contest_id)
                        .where(Contest.team_id == team_id, Contest.id == contest_id,
                               ContestProblem.problem_id == Problem.id).correlate(Problem).exists())
        own_org = and_(team_org_problem(team_id), or_(admin, member, retained))

    return or_(
        and_(Problem.org_id.is_(None), Problem.visibility == ProblemVisibility.PUBLIC),
        and_(same_org_reference(team_id), or_(Problem.org_id.is_(None), team_org_problem(team_id))),
        own_org,
    )


class ProblemRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def team_problem_access(self, team_id: uuid.UUID, problem_id: uuid.UUID):
        return (await self.db.execute(
            select(
                Problem.status, Problem.org_id, Problem.visibility,
                same_org_reference(team_id).label("referenced"),
                team_org_problem(team_id).label("in_team_org"),
            )
            .where(Problem.id == problem_id)
        )).first()

    async def get_by_id(self, problem_id: uuid.UUID) -> Problem | None:
        return await self.db.get(Problem, problem_id)

    async def get_by_ids(self, problem_ids: list[uuid.UUID]) -> list[Problem]:
        """批量读取题目行（团队薄引用列表回源，避免逐题 N+1）。"""
        if not problem_ids:
            return []
        stmt = select(Problem).where(Problem.id.in_(problem_ids))
        return list((await self.db.execute(stmt)).scalars())

    async def get_titles(self, problem_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        """批量读取题目标题（社区管理列表定位用；缺失题目不出现在结果中）。"""
        if not problem_ids:
            return {}
        stmt = select(Problem.id, Problem.title).where(Problem.id.in_(problem_ids))
        return {pid: title for pid, title in (await self.db.execute(stmt)).all()}

    async def get_team_source(
        self, team_id: uuid.UUID, source_problem_id: uuid.UUID
    ) -> TeamProblemRef | None:
        """团队是否已引用某真实题（引用防重，基于 team_problem_refs）。"""
        stmt = select(TeamProblemRef).where(
            TeamProblemRef.team_id == team_id,
            TeamProblemRef.problem_id == source_problem_id,
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def create(self, problem: Problem) -> Problem:
        self.db.add(problem)
        await self.db.flush()
        return problem

    async def add_team_ref(
        self, team_id: uuid.UUID, problem_id: uuid.UUID, referenced_by: uuid.UUID
    ) -> None:
        """团队题库引用关系（引用即授权，docs/contracts.md §6）。"""
        self.db.add(
            TeamProblemRef(
                team_id=team_id, problem_id=problem_id, referenced_by=referenced_by
            )
        )
        await self.db.flush()

    async def archive_by_org(self, org_id: uuid.UUID) -> None:
        """组织解散：组织题库题目统一归档。"""
        await self.db.execute(
            update(Problem)
            .where(
                Problem.org_id == org_id,
                Problem.status != ProblemStatus.ARCHIVED,
            )
            .values(status=ProblemStatus.ARCHIVED)
            .execution_options(synchronize_session=False)
        )
        await self.db.flush()

    async def get_existing_title_signatures(self) -> dict[str, set[str]]:
        """标题 -> 题面 sha256 集合；同名但内容不同的题允许导入。"""
        rows = (await self.db.execute(select(Problem.title, Problem.description))).all()
        result: dict[str, set[str]] = {}
        for title, description in rows:
            digest = hashlib.sha256((description or "").encode("utf-8")).hexdigest()
            result.setdefault(title, set()).add(digest)
        return result


    async def bump_counters(self, problem_id: uuid.UUID, *, accepted: bool) -> None:
        """通过率计数 upsert 原子累加（INSERT ... ON CONFLICT，并发安全；docs/contracts.md §10）。

        计数行不存在时自动创建；统计口径由调用方保证。
        """
        step_accepted = 1 if accepted else 0
        stmt = (
            pg_insert(ProblemCounter)
            .values(problem_id=problem_id, submission_count=1, accepted_count=step_accepted)
            .on_conflict_do_update(
                index_elements=[ProblemCounter.problem_id],
                set_={
                    # 键用 Column 对象（= 目标表列）；值中同名列引用的是已存在行（DO UPDATE SET col = col + 1 语义）
                    ProblemCounter.submission_count: ProblemCounter.submission_count + 1,
                    ProblemCounter.accepted_count: ProblemCounter.accepted_count + step_accepted,
                    ProblemCounter.updated_at: func.now(),
                },
            )
        )
        await self.db.execute(stmt)

    async def counters_for(self, problem_ids: list[uuid.UUID]) -> dict[uuid.UUID, ProblemCounter]:
        """按 id 批量取通过率计数行（无记录的 id 不在返回中）。"""
        if not problem_ids:
            return {}
        rows = (
            await self.db.execute(
                select(ProblemCounter).where(ProblemCounter.problem_id.in_(problem_ids))
            )
        ).scalars()
        return {row.problem_id: row for row in rows}

    async def count_team_refs(self, team_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """批量统计各团队引用的题目数（团队空间管理端展示用）。"""
        if not team_ids:
            return {}
        rows = await self.db.execute(
            select(TeamProblemRef.team_id, func.count())
            .where(TeamProblemRef.team_id.in_(team_ids))
            .group_by(TeamProblemRef.team_id)
        )
        return {team_id: int(count) for team_id, count in rows.all()}

    async def solve_status_map(
        self, user_id: uuid.UUID, problem_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, bool]:
        """按题批量返回当前用户作答状态（题库列表 solved 标识）。

        True=已通过（存在 AC 提交）；False=已尝试未通过；用户未提交过的题不在返回中。
        验题提交为管理动作不计入（与 problem_counters 口径一致）；
        走 ix_submissions_user_problem_created (user_id, problem_id) 前缀，页大小 ≤100 毫秒级。
        """
        if not problem_ids:
            return {}
        rows = (
            await self.db.execute(
                select(
                    Submission.problem_id,
                    func.bool_or(Submission.status == SubmissionStatus.ACCEPTED).label("solved"),
                )
                .where(
                    *learning_history(user_id),
                    Submission.problem_id.in_(problem_ids),
                )
                .group_by(Submission.problem_id)
            )
        ).all()
        return {row.problem_id: bool(row.solved) for row in rows}

    async def verification_snapshot_fields(self, problem_ids: list[uuid.UUID]) -> list:
        """批量取重验判定所需字段（id / verified_at / samples_updated_at / pending_case_ids / pending_spj_oss_id）。"""
        if not problem_ids:
            return []
        return list(
            (
                await self.db.execute(
                    select(
                        Problem.id,
                        Problem.verified_at,
                        Problem.samples_updated_at,
                        Problem.pending_case_ids,
                        Problem.pending_spj_oss_id,
                    ).where(Problem.id.in_(problem_ids))
                )
            ).all()
        )

    async def list_published(
        self,
        query: ProblemQuery,
        visible: ProblemVisibilityFilter,
    ) -> tuple[list[Row], int]:
        """题库列表：scope=all 仅 published+public（组织题不进题库中心）；
        scope=mine 为管理视图（admin 见全量，其余用户见所在组织的组织题聚合 +
        本人创建的存量题，docs/contracts.md §7 / orgs.md）。"""
        conditions = []
        if query.scope == ProblemScope.MINE:
            if not visible.see_all and visible.viewer_id is not None:
                # 组织题库聚合（成员全员可见，按组织过滤而非创建人）∪ 本人创建
                conditions.append(
                    or_(
                        Problem.org_id.in_(visible.org_ids),
                        and_(Problem.org_id.is_(None), Problem.owner_id == visible.viewer_id),
                    )
                )
            if query.status:
                conditions.append(Problem.status == query.status)
            # 来源过滤（题目管理页）：solo=全站题 / org=组织题
            if query.ownership == "solo":
                conditions.append(Problem.org_id.is_(None))
            elif query.ownership == "org":
                conditions.append(Problem.org_id.is_not(None))
        elif query.mine and visible.viewer_id is not None:
            # 题库中心「我的」勾选：仅本人已发布的**全站题**（任意可见性，含私有已发布；
            # 组织 / 团队题目属封闭空间，即使是自己创建 / 引用的也不进题库中心）
            conditions.extend([
                Problem.owner_id == visible.viewer_id,
                Problem.status == ProblemStatus.PUBLISHED,

                Problem.org_id.is_(None),
            ])
        else:
            conditions.extend([Problem.status == ProblemStatus.PUBLISHED, Problem.visibility == ProblemVisibility.PUBLIC])
        if query.keyword:
            conditions.append(Problem.title.ilike(f"%{query.keyword}%"))
        tag_names = list(dict.fromkeys(query.tags))
        if tag_names:
            tagged = (
                select(ProblemTagRelation.problem_id)
                .join(ProblemTag, ProblemTag.id == ProblemTagRelation.tag_id)
                .where(ProblemTag.name.in_(tag_names))
            )
            if len(tag_names) > 1:
                # Match every selected tag before counting and paginating.
                tagged = tagged.group_by(ProblemTagRelation.problem_id).having(
                    func.count(func.distinct(ProblemTag.name)) == len(tag_names)
                )
            conditions.append(Problem.id.in_(tagged))
        # 难度分闭区间筛选（未评分题目不落在任何区间内）
        if query.difficulty_min is not None:
            conditions.append(Problem.difficulty >= query.difficulty_min)
        if query.difficulty_max is not None:
            conditions.append(Problem.difficulty <= query.difficulty_max)
        total = (
            await self.db.scalar(select(func.count()).select_from(Problem).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(*PROBLEM_LIST_COLUMNS)
                    .where(*conditions)
                    .order_by(Problem.created_at.desc())
                    .offset((query.page - 1) * query.page_size)
                    .limit(query.page_size)
                )
            ).all()
        )
        return rows, int(total)

    async def list_team_problems(
        self,
        team_id: uuid.UUID,
        *,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Row], int]:
        """团队题库列表（docs/contracts.md §6）：即该团队引用（team_problem_refs）的真实题
        （全站 / 组织），题目二元化后不再有团队壳行，成员与管理同看源题（已发布）。
        """
        conditions: list = [
            TeamProblemRef.team_id == team_id,
            or_(Problem.org_id.is_(None), same_org_reference(team_id)),
            Problem.status == ProblemStatus.PUBLISHED,
        ]
        if status:
            conditions.append(Problem.status == status)
        if keyword:
            conditions.append(Problem.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(
                select(func.count())
                .select_from(Problem)
                .join(TeamProblemRef, TeamProblemRef.problem_id == Problem.id)
                .where(*conditions)
            )
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(*PROBLEM_LIST_COLUMNS)
                    .join(TeamProblemRef, TeamProblemRef.problem_id == Problem.id)
                    .where(*conditions)
                    .order_by(TeamProblemRef.referenced_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).all()
        )
        return rows, int(total)

    async def list_team_arrangeable(
        self,
        team_id: uuid.UUID,
        problem_ids: list[uuid.UUID], *, viewer_id: uuid.UUID,
        set_id: uuid.UUID | None = None, contest_id: uuid.UUID | None = None,
    ) -> list[Row]:
        """校验与候选搜索共用团队、组织和发布范围。"""
        if not problem_ids:
            return []
        return list(
            (
                await self.db.execute(
                    select(Problem.id, Problem.org_id).where(
                        Problem.id.in_(problem_ids),
                        Problem.status == ProblemStatus.PUBLISHED,
                        team_arrangeable(team_id, viewer_id, set_id=set_id, contest_id=contest_id),
                    )
                )
            ).all()
        )

    async def list_team_arrangeable_search(
        self,
        team_id: uuid.UUID,
        *,
        viewer_id: uuid.UUID,
        keyword: str | None,
        page: int,
        page_size: int,
        org_only: bool = False,
    ) -> tuple[list[Row], int]:
        """按团队与操作者授权筛选后计数、分页。"""
        conditions: list = [
            Problem.status == ProblemStatus.PUBLISHED,
            team_arrangeable(team_id, viewer_id),
        ]
        if org_only:
            conditions.append(team_org_problem(team_id))
        if keyword:
            conditions.append(Problem.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(select(func.count()).select_from(Problem).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(*PROBLEM_LIST_COLUMNS)
                    .where(*conditions)
                    .order_by(Problem.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).all()
        )
        return rows, int(total)


    async def list_org_arrangeable_search(
        self,
        org_id: uuid.UUID,
        *,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Row], int]:
        """组织题单编排候选搜索：已发布 +（本组织组织题 ∪ 全站公开题），标题模糊。"""
        conditions: list = [
            Problem.status == ProblemStatus.PUBLISHED,
            or_(
                Problem.org_id == org_id,
                and_(
                    Problem.org_id.is_(None),
                    Problem.visibility == ProblemVisibility.PUBLIC,
                ),
            ),
        ]
        if keyword:
            conditions.append(Problem.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(select(func.count()).select_from(Problem).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(*PROBLEM_LIST_COLUMNS)
                    .where(*conditions)
                    .order_by(Problem.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).all()
        )
        return rows, int(total)


    @staticmethod
    def _referenceable_conditions(
        team_id: uuid.UUID, org_id: uuid.UUID | None, include_org: bool
    ) -> list:
        """团队可引用题目的唯一条件集：已发布 +（本组织组织题 ∪ 全站公开）+ 未被该团队引用。"""
        org_clause = (
            Problem.org_id == org_id if (org_id is not None and include_org) else false()
        )
        ref_subq = select(TeamProblemRef.problem_id).where(
            TeamProblemRef.team_id == team_id
        )
        return [
            Problem.status == ProblemStatus.PUBLISHED,
            or_(
                org_clause,
                Problem.visibility == ProblemVisibility.PUBLIC,
            ),
            Problem.id.not_in(ref_subq),
        ]

    async def get_referenceable(
        self,
        team_id: uuid.UUID,
        org_id: uuid.UUID | None,
        *,
        include_org: bool,
        problem_id: uuid.UUID,
    ) -> Problem | None:
        """单题可引用判定（与引用候选列表共用同一条件集）。"""
        conditions = self._referenceable_conditions(team_id, org_id, include_org)
        stmt = select(Problem).where(Problem.id == problem_id, *conditions)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def list_referenceable(
        self,
        team_id: uuid.UUID,
        org_id: uuid.UUID | None,
        *,
        include_org: bool = True,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Row], int]:
        """团队题目引用候选（引用页列表）：已发布 + 非团队题 +（本组织组织题 ∪ 全站公开）
        + 未被该团队引用过（同团队同源仅一份快照，docs/contracts.md §6.4）。

        `include_org=False`（调用方非组织成员）时只返回全站公开题，组织题完全不可见。
        """
        conditions = self._referenceable_conditions(team_id, org_id, include_org)
        if keyword:
            conditions.append(Problem.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(select(func.count()).select_from(Problem).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(*PROBLEM_LIST_COLUMNS)
                    .where(*conditions)
                    .order_by(Problem.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).all()
        )
        return rows, int(total)

    async def list_org_problems(
        self,
        org_id: uuid.UUID,
        *,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Problem], int]:
        """组织题库列表（docs/contracts.md §5）：缺省仅 published；status='draft'
        草稿视图（全组织草稿均可见可编辑，无个人私稿）；归档任何视图不返回。"""
        conditions: list = [Problem.org_id == org_id]
        if status == ProblemStatus.DRAFT:
            conditions.append(Problem.status == ProblemStatus.DRAFT)
        elif status == ProblemStatus.PUBLISHED or status is None:
            conditions.append(Problem.status == ProblemStatus.PUBLISHED)
        else:
            # 归档在组织空间任何视图不返回
            conditions.append(false())
        if keyword:
            conditions.append(Problem.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(select(func.count()).select_from(Problem).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(Problem)
                    .where(*conditions)
                    .order_by(Problem.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, int(total)
