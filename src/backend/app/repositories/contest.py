"""比赛仓储：Contest 数据访问与提交行视图。"""
from __future__ import annotations
import uuid
from datetime import datetime
from types import SimpleNamespace
from sqlalchemy.dialects.postgresql import insert as pg_insert

from sqlalchemy import Row, and_, case, delete, distinct, false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer
from app.enums import (
    ContestStatus,
    ContestType,
    ContestVisibility,
    ProblemStatus,
    ProblemVisibility,
    RegistrationStatus,
    RoleCode,
    SubmissionStatus,
    SubmitType,
)
from app.models.contest import (
    Contest,
    ContestInviteGrant,
    ContestProblem,
    ContestRegistration,
)
from app.models.judge import Submission
from app.models.problem import Problem
from app.models.user import Role, User, UserRole
from app.repositories.problem import same_org_reference, team_arrangeable
from app.repositories.role import RoleRepository
from app.utils.datetime import utcnow


def _phase_filter(status: str, now: datetime):
    if status == ContestStatus.SCHEDULED:
        return Contest.start_time > now
    if status == ContestStatus.RUNNING:
        return and_(Contest.start_time <= now, Contest.end_time > now)
    if status == ContestStatus.FINISHED:
        return Contest.end_time <= now
    return false()


def _has_current_invite_grant(user_id: uuid.UUID):
    return (
        select(ContestInviteGrant.user_id)
        .where(
            ContestInviteGrant.contest_id == Contest.id,
            ContestInviteGrant.user_id == user_id,
            ContestInviteGrant.token_hash == Contest.invite_token_hash,
        )
        .correlate(Contest)
        .exists()
    )


def _has_current_team_contest_role(user_id: uuid.UUID, codes: tuple[RoleCode, ...]):
    return (
        RoleRepository.active_team_roles(user_id)
        .where(UserRole.object_id == Contest.team_id, Role.code.in_(codes))
        .correlate(Contest)
        .exists()
    )


def participant_history_visible(user_id: uuid.UUID, *, site_admin: bool):
    """Personal history requires current admission to an unlisted contest.

    The calling query must already constrain the records to this participant.
    Team histories additionally require a current active team role, just like
    virtual participation; a site's administrative access is separate.
    """
    team_manager = _has_current_team_contest_role(
        user_id, (RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN),
    )
    team_member = _has_current_team_contest_role(
        user_id, (RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER),
    )
    current_team_scope = or_(Contest.contest_type != ContestType.TEAM, team_member)
    can_manage = or_(
        site_admin,
        and_(Contest.contest_type == ContestType.PUBLIC, Contest.owner_id == user_id),
        and_(Contest.contest_type == ContestType.TEAM, team_manager),
    )
    registered = (
        select(ContestRegistration.id)
        .where(
            ContestRegistration.contest_id == Contest.id,
            ContestRegistration.user_id == user_id,
            ContestRegistration.status == RegistrationStatus.REGISTERED,
        )
        .correlate(Contest)
        .exists()
    )
    return or_(
        Contest.visibility == ContestVisibility.LISTED,
        and_(current_team_scope, or_(can_manage, registered, _has_current_invite_grant(user_id))),
    )


class ContestRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, contest_id: uuid.UUID) -> Contest | None:
        return await self.db.get(Contest, contest_id)

    async def lock(self, contest_id: uuid.UUID, *, shared: bool = False) -> Contest | None:
        return await self.db.scalar(
            select(Contest).where(Contest.id == contest_id)
            .with_for_update(read=shared).execution_options(populate_existing=True)
        )

    async def has_invite_grant(self, contest_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        return bool(await self.db.scalar(
            select(_has_current_invite_grant(user_id)).select_from(Contest).where(Contest.id == contest_id)
        ))

    async def grant_invite(self, contest_id: uuid.UUID, user_id: uuid.UUID, token_hash: str) -> None:
        insert = pg_insert(ContestInviteGrant).values(
            contest_id=contest_id, user_id=user_id, token_hash=token_hash,
        )
        await self.db.execute(insert.on_conflict_do_update(
            index_elements=[ContestInviteGrant.contest_id, ContestInviteGrant.user_id],
            set_={"token_hash": insert.excluded.token_hash},
        ))

    async def list_participant_identifiers(
        self, contest_id: uuid.UUID, user_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, str | None]:
        rows = await self.db.execute(
            select(ContestRegistration.user_id, ContestRegistration.participant_identifier).where(
                ContestRegistration.contest_id == contest_id,
                ContestRegistration.user_id.in_(user_ids),
                ContestRegistration.status == RegistrationStatus.REGISTERED,
            )
        )
        return dict(rows.tuples().all())

    async def create(self, contest: Contest) -> Contest:
        self.db.add(contest)
        await self.db.flush()
        return contest


    async def list_public(
        self, *, page: int, page_size: int, status: str | None, keyword: str | None = None, now: datetime | None = None
    ) -> tuple[list[Contest], int]:
        """比赛中心：仅公开比赛，可按状态过滤与名称关键字搜索，开赛时间倒序。"""
        conditions = [Contest.contest_type == ContestType.PUBLIC, Contest.visibility == ContestVisibility.LISTED]
        if status:
            conditions.append(_phase_filter(status, now or utcnow()))
        if keyword:
            conditions.append(Contest.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(select(func.count()).select_from(Contest).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(Contest)
                    # 摘要不需要公告正文（潜在大字段），但保留 description 供 ContestSummary
                    .options(defer(Contest.announcement))
                    .where(*conditions)
                    .order_by(Contest.start_time.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, int(total)

    async def list_manage(
        self, *, page: int, page_size: int, status: str | None, keyword: str | None = None,
        owner_id: uuid.UUID | None = None,
        contest_type: ContestType | None = None,
    ) -> tuple[list[Contest], int]:
        """管理视图：全部状态比赛；owner_id 非 None 时仅该创建者（单一所有权模型）；
        contest_type 缺省 = 全量（公开 + 团队），显式传入按类型过滤。"""
        conditions = []
        if contest_type is not None:
            conditions.append(Contest.contest_type == contest_type)
        if owner_id is not None:
            conditions.append(Contest.owner_id == owner_id)
        if status:
            conditions.append(Contest.status == status)
        if keyword:
            conditions.append(Contest.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(select(func.count()).select_from(Contest).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(Contest)
                    .options(defer(Contest.announcement))
                    .where(*conditions)
                    .order_by(Contest.start_time.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, int(total)

    async def list_team(
        self,
        team_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        status: str | None,
        keyword: str | None = None,
        include_unlisted: bool = False,
        now: datetime | None = None,
    ) -> tuple[list[Contest], int]:
        """团队比赛列表（docs/contracts.md §6.4）：本团队全部状态比赛，开赛时间倒序。"""
        conditions: list = [Contest.contest_type == ContestType.TEAM, Contest.team_id == team_id]
        if not include_unlisted:
            conditions.append(Contest.visibility == ContestVisibility.LISTED)
        if status:
            conditions.append(_phase_filter(status, now) if now is not None else Contest.status == status)
        if keyword:
            conditions.append(Contest.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(select(func.count()).select_from(Contest).where(*conditions))
        ) or 0
        rows = list(
            (
                await self.db.execute(
                    select(Contest)
                    .where(*conditions)
                    .order_by(Contest.start_time.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return rows, int(total)

    async def count_registrations(self, contest_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not contest_ids:
            return {}
        rows = await self.db.execute(
            select(ContestRegistration.contest_id, func.count())
            .where(
                ContestRegistration.contest_id.in_(contest_ids),
                ContestRegistration.status == RegistrationStatus.REGISTERED,
            )
            .group_by(ContestRegistration.contest_id)
        )
        return {cid: int(count) for cid, count in rows.all()}

    async def count_problems(self, contest_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        if not contest_ids:
            return {}
        rows = await self.db.execute(
            select(ContestProblem.contest_id, func.count())
            .where(ContestProblem.contest_id.in_(contest_ids))
            .group_by(ContestProblem.contest_id)
        )
        return {cid: int(count) for cid, count in rows.all()}

    async def count_team_contests(self, team_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """批量统计各团队的团队比赛数（团队空间管理端展示用）。"""
        if not team_ids:
            return {}
        rows = await self.db.execute(
            select(Contest.team_id, func.count())
            .where(
                Contest.team_id.in_(team_ids),
                Contest.contest_type == ContestType.TEAM,
            )
            .group_by(Contest.team_id)
        )
        return {team_id: int(count) for team_id, count in rows.all()}

    # ---------------- 报名 ----------------

    async def get_registration(
        self, contest_id: uuid.UUID, user_id: uuid.UUID
    ) -> ContestRegistration | None:
        return await self.db.scalar(
            select(ContestRegistration).where(
                ContestRegistration.contest_id == contest_id,
                ContestRegistration.user_id == user_id,
            )
        )

    async def register(self, contest_id: uuid.UUID, user_id: uuid.UUID, participant_identifier: str | None) -> bool:
        """仅在新建报名或重新启用已取消报名时返回成功，并发重复返回 False。"""
        insert = pg_insert(ContestRegistration).values(
            contest_id=contest_id, user_id=user_id, status=RegistrationStatus.REGISTERED,
            participant_identifier=participant_identifier,
        )
        statement = insert.on_conflict_do_update(
            index_elements=[ContestRegistration.contest_id, ContestRegistration.user_id],
            set_={"status": insert.excluded.status, "participant_identifier": insert.excluded.participant_identifier},
            where=ContestRegistration.status != RegistrationStatus.REGISTERED,
        ).returning(ContestRegistration.id)
        return await self.db.scalar(statement) is not None

    async def list_contest_registrations(
        self,
        contest_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[Row[tuple[uuid.UUID, str, str | None, datetime, str | None]]], int]:
        """实际报名名单与 registered_count 同口径，不加载用户敏感字段。"""
        conditions = [
            ContestRegistration.contest_id == contest_id,
            ContestRegistration.status == RegistrationStatus.REGISTERED,
        ]
        if keyword and (needle := keyword.strip()):
            conditions.append(or_(
                User.nickname.icontains(needle, autoescape=True),
                ContestRegistration.participant_identifier.icontains(needle, autoescape=True),
            ))
        rows_query = (
            select(
                ContestRegistration.user_id,
                User.nickname,
                User.avatar_url,
                ContestRegistration.created_at.label("registered_at"),
                ContestRegistration.participant_identifier,
            )
            .select_from(ContestRegistration)
            .join(User, User.id == ContestRegistration.user_id)
            .where(*conditions)
        )
        total = await self.db.scalar(
            rows_query.with_only_columns(func.count(), maintain_column_froms=True)
        )
        rows = await self.db.execute(
            rows_query.order_by(ContestRegistration.created_at.desc(), ContestRegistration.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(rows.all()), int(total or 0)

    async def list_user_registrations(
        self, user_id: uuid.UUID, *, page: int, page_size: int, status: str | None,
        keyword: str | None = None, site_admin: bool,
    ) -> tuple[list[tuple[ContestRegistration, Contest]], int]:
        """我的比赛：报名记录 join 比赛，按开赛时间倒序；keyword 模糊匹配比赛名称。"""
        conditions = [
            ContestRegistration.user_id == user_id,
            # 列表可见场次的本人报名历史保留原口径；隐藏场次不披露无权摘要。
            participant_history_visible(user_id, site_admin=site_admin),
        ]
        if status:
            conditions.append(ContestRegistration.status == status)
        if keyword:
            conditions.append(Contest.title.ilike(f"%{keyword}%"))
        total = (
            await self.db.scalar(
                select(func.count())
                .select_from(ContestRegistration)
                .join(Contest, Contest.id == ContestRegistration.contest_id)
                .where(*conditions)
            )
        ) or 0
        rows = (
            await self.db.execute(
                select(ContestRegistration, Contest)
                .join(Contest, Contest.id == ContestRegistration.contest_id)
                .where(*conditions)
                .order_by(Contest.start_time.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return [(reg, contest) for reg, contest in rows], int(total)

    # ---------------- 题目编排 ----------------

    async def list_contest_problems(
        self, contest_id: uuid.UUID, *, team_id: uuid.UUID | None = None,
        problem_id: uuid.UUID | None = None,
    ) -> list[tuple[ContestProblem, SimpleNamespace]]:
        """比赛题目（仅列表所需元信息），按 sort_order 排列。

        比赛详情 / 榜单 / 滚榜只用 id / title / difficulty / visibility，
        不读取题面、样例、测试点集合等大字段（docs/architecture.md §4）。
        """
        reference = same_org_reference(team_id) if team_id else false()
        stmt = (
            select(ContestProblem, Problem.id, Problem.title, Problem.difficulty,
                   Problem.visibility, Problem.status, Problem.org_id, reference.label("referenced"))
            .join(Problem, Problem.id == ContestProblem.problem_id)
            .where(ContestProblem.contest_id == contest_id)
            .order_by(ContestProblem.sort_order)
        )
        if problem_id is not None:
            stmt = stmt.where(ContestProblem.problem_id == problem_id)
        rows = await self.db.execute(stmt)
        return [
            (cp, SimpleNamespace(id=pid, title=title, difficulty=difficulty, visibility=visibility,
                                 status=status, org_id=org_id, referenced=referenced))
            for cp, pid, title, difficulty, visibility, status, org_id, referenced in rows
        ]

    async def get_contest_problem(
        self, contest_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ContestProblem | None:
        return await self.db.scalar(
            select(ContestProblem).where(
                ContestProblem.contest_id == contest_id,
                ContestProblem.problem_id == problem_id,
            )
        )

    async def solve_status_map_for_contest(
        self, contest_id: uuid.UUID, user_id: uuid.UUID, problem_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, bool]:
        """本人在该比赛内的作答状态（详情题目列表 solved 标识，比赛提交口径）：

        True=本场存在 AC 提交；False=本场已尝试未通过；未提交过的题不在返回中。
        仅统计 submit_type=contest 且 contest_id 匹配的本场比赛提交
        （练习 / 验题通过不算作本场已解出；补题提交计入）。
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
                    Submission.contest_id == contest_id,
                    Submission.user_id == user_id,
                    Submission.contest_phase.in_(("official", "post")),
                    Submission.submit_type == SubmitType.CONTEST,
                    Submission.problem_id.in_(problem_ids),
                )
                .group_by(Submission.problem_id)
            )
        ).all()
        return {row.problem_id: bool(row.solved) for row in rows}

    async def problem_submission_stats(
        self,
        contest_id: uuid.UUID,
        problem_ids: list[uuid.UUID],
        *,
        cutoff: datetime | None = None,
    ) -> dict[uuid.UUID, tuple[int, int]]:
        """本场逐题统计：通过人数（按 user 去重）+ 提交数。

        口径与本场榜单一致：仅 submit_type=contest 且排除赛后补题；
        cutoff 非空时只统计该时刻之前的提交（封榜期与榜单同边界，不泄漏赛果）。
        返回 {problem_id: (accepted_count, submission_count)}。
        """
        if not problem_ids:
            return {}
        conditions = [
            Submission.contest_id == contest_id,
            Submission.submit_type == SubmitType.CONTEST,
            Submission.contest_phase == "official",
            Submission.problem_id.in_(problem_ids),
        ]
        if cutoff is not None:
            conditions.append(Submission.created_at < cutoff)
        rows = (
            await self.db.execute(
                select(
                    Submission.problem_id,
                    func.count(
                        distinct(
                            case(
                                (Submission.status == SubmissionStatus.ACCEPTED, Submission.user_id),
                            )
                        )
                    ).label("accepted_count"),
                    func.count(Submission.id).label("submission_count"),
                )
                .where(*conditions)
                .group_by(Submission.problem_id)
            )
        ).all()
        return {
            row.problem_id: (int(row.accepted_count), int(row.submission_count)) for row in rows
        }

    async def replace_problems(self, contest_id: uuid.UUID, rows: list[ContestProblem]) -> None:
        await self.db.execute(delete(ContestProblem).where(ContestProblem.contest_id == contest_id))
        self.db.add_all(rows)
        await self.db.flush()

    async def list_arrangeable(
        self, problem_ids: list[uuid.UUID],
        *, team_id: uuid.UUID | None = None,
    ) -> list[Problem]:
        """编排候选校验：已发布且（全站公开）题目（docs/contracts.md §9）。

        - 全站编排（team_id=None）：一律排除团队 / 组织封闭空间题目
          （team_id / org_id 非空）——团队与组织是封闭空间，封闭题目不得流入公开比赛
        - 团队编排（team_id 非 None）：放开该团队已引用的题（引用即真实题）与全站公开题
          （组织题须先引用进团队）
        """
        if not problem_ids:
            return []
        conditions: list = [
            Problem.id.in_(problem_ids),
            Problem.status == ProblemStatus.PUBLISHED,
        ]
        if team_id is None:
            conditions.append(Problem.org_id.is_(None))
            conditions.append(Problem.visibility == ProblemVisibility.PUBLIC)
        else:
            conditions.append(team_arrangeable(team_id))
        return list(
            (await self.db.execute(select(Problem).where(*conditions))).scalars()
        )

    async def search_arrangeable(
        self,
        *,
        keyword: str | None,
        page: int,
        page_size: int,
        team_id: uuid.UUID | None = None,
    ) -> tuple[list[Problem], int]:
        """编排页题目搜索：已发布且全站公开，标题模糊，创建时间倒序。

        团队比赛编排（team_id 非 None）额外包含该团队题目（快照）。
        """
        conditions: list = [
            Problem.status == ProblemStatus.PUBLISHED,
        ]
        if team_id is None:
            conditions.append(Problem.org_id.is_(None))
            conditions.append(Problem.visibility == ProblemVisibility.PUBLIC)
        else:
            conditions.append(team_arrangeable(team_id))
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
