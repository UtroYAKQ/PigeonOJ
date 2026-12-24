"""个人错题本仓储。"""
from __future__ import annotations
import uuid
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Row
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.team import Team, TeamProblemRef
from app.enums import ContestType, ProblemStatus, ProblemVisibility, RegistrationStatus, RoleCode
from app.models.user import Role
from app.models.contest import Contest, ContestProblem, ContestRegistration
from app.repositories.role import RoleRepository
from app.models.problem import (
    Problem,
    UserProblemBookmark,
)
from app.repositories.problem import PROBLEM_LIST_COLUMNS
from app.utils.datetime import utcnow


def practice_condition(visible):
    """公开题、独立管理权、有效团队引用或赛后比赛授权。搜索与分页复用。"""
    published = Problem.status == ProblemStatus.PUBLISHED
    if visible.see_all:
        return published
    roles = RoleRepository.active_team_roles(visible.viewer_id).where(
        Role.code.in_([RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER])
    ).subquery()
    referenced = (
        select(TeamProblemRef.id)
        .join(Team, Team.id == TeamProblemRef.team_id)
        .join(roles, roles.c.object_id == Team.id)
        .where(TeamProblemRef.problem_id == Problem.id,
               or_(Problem.org_id.is_(None), Team.org_id == Problem.org_id))
        .correlate(Problem).exists()
    )
    # 与 ContestPolicy 的赛后 VIEW_PROBLEMS/full_access 一致：
    # 私有全站题必须有仍有效的正式报名或比赛管理权；团队赛仍要求当前团队角色。
    # 隐藏赛的报名或管理权本身满足入场门，不将仅持邀请链接视作私有题授权。
    # 组织题还须现存同组织团队引用，已由上面的 referenced 分支涵盖。
    registered = select(ContestRegistration.id).where(
        ContestRegistration.contest_id == Contest.id,
        ContestRegistration.user_id == visible.viewer_id,
        ContestRegistration.status == RegistrationStatus.REGISTERED,
    ).correlate(Contest).exists()
    contest_team_role = select(roles.c.object_id).where(
        roles.c.object_id == Contest.team_id,
    ).correlate(Contest).exists()
    contest_team_manager = select(roles.c.object_id).where(
        roles.c.object_id == Contest.team_id,
        roles.c.code.in_([RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN]),
    ).correlate(Contest).exists()
    public_contest = Contest.contest_type == ContestType.PUBLIC
    team_contest = Contest.contest_type == ContestType.TEAM
    contest_source = and_(Problem.org_id.is_(None), select(ContestProblem.problem_id)
        .join(Contest, Contest.id == ContestProblem.contest_id)
        .where(
            ContestProblem.problem_id == Problem.id,
            Contest.end_time <= utcnow(),
            or_(public_contest, and_(team_contest, contest_team_role)),
            or_(registered, and_(public_contest, Contest.owner_id == visible.viewer_id),
                and_(team_contest, contest_team_manager)),
        ).correlate(Problem).exists())
    return and_(published, or_(
        and_(Problem.org_id.is_(None), or_(Problem.visibility == ProblemVisibility.PUBLIC,
                                           Problem.owner_id == visible.viewer_id)),
        Problem.org_id.in_(visible.org_ids), referenced, contest_source,
    ))


class BookmarkRepository:
    """错题本收藏数据访问（user_problem_bookmarks）。"""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def exists(self, user_id: uuid.UUID, problem_id: uuid.UUID) -> bool:
        row = await self.db.scalar(
            select(UserProblemBookmark.id).where(
                UserProblemBookmark.user_id == user_id,
                UserProblemBookmark.problem_id == problem_id,
            )
        )
        return row is not None

    async def add(self, user_id: uuid.UUID, problem_id: uuid.UUID) -> None:
        """收藏（幂等）：唯一约束冲突时忽略，保证重复收藏不报错。"""
        stmt = (
            pg_insert(UserProblemBookmark)
            .values(user_id=user_id, problem_id=problem_id)
            .on_conflict_do_nothing(index_elements=["user_id", "problem_id"])
        )
        await self.db.execute(stmt)
        await self.db.flush()

    async def remove(self, user_id: uuid.UUID, problem_id: uuid.UUID) -> None:
        """取消收藏（幂等）：不存在也无副作用。"""
        await self.db.execute(
            delete(UserProblemBookmark).where(
                UserProblemBookmark.user_id == user_id,
                UserProblemBookmark.problem_id == problem_id,
            )
        )
        await self.db.flush()

    async def list_page(
        self,
        user_id: uuid.UUID,
        *,
        visible,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Row], int]:
        """保留失去权限的收藏，按收藏时间分页。"""
        conditions = [UserProblemBookmark.user_id == user_id]
        escaped = (keyword or "").strip()
        if escaped:
            escaped = escaped.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions.append(practice_condition(visible))
            conditions.append(Problem.title.ilike(f"%{escaped}%", escape="\\"))
        total = (
            await self.db.scalar(
                select(func.count())
                .select_from(Problem)
                .join(UserProblemBookmark, UserProblemBookmark.problem_id == Problem.id)
                .where(*conditions)
            )
        ) or 0
        rows = (
            await self.db.execute(
                select(*PROBLEM_LIST_COLUMNS)
                .join(UserProblemBookmark, UserProblemBookmark.problem_id == Problem.id)
                .where(*conditions)
                .order_by(UserProblemBookmark.created_at.desc(), UserProblemBookmark.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return list(rows), int(total)

    async def practice_candidates(self, visible, ids: set[uuid.UUID]):
        return (await self.db.execute(
            select(Problem.id, Problem.org_id, Problem.visibility, Problem.owner_id)
            .where(Problem.id.in_(ids), practice_condition(visible))
        )).all()
