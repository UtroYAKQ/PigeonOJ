"""团队域查询与视图装配：列表 / 详情 / 成员 / 管理视图。"""
from __future__ import annotations

import uuid

from app.access import team_level
from app.core.exceptions import APIError, AUTH_FORBIDDEN, AUTH_NOT_LOGGED_IN
from app.enums import RoleLevel, TeamMemberStatus, TeamStatus, TeamVisibility
from app.models.org import Organization
from app.models.team import Team
from app.models.user import User
from app.schemas.team import (
    TeamAdminDetail,
    TeamAdminSummary,
    TeamDetail,
    TeamMemberBrief,
    TeamMemberOut,
    TeamSummary,
)
from app.services.team.summary import to_summaries


class TeamQueryCases:
    async def is_active_member(self, team_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """单个用户是否在册（跨域只读判断用，单条查询）。"""
        return await self.teams.get_active_member(team_id, user_id) is not None

    async def list_active_member_briefs(self, team_id: uuid.UUID) -> list[TeamMemberBrief]:
        """全部在册成员最小信息（排行榜等需要昵称的场景；不分页）。"""
        return await self.teams.list_active_member_briefs(team_id)

    async def list_active_member_ids(self, team_id: uuid.UUID) -> list[uuid.UUID]:
        """全部在册成员 id（提交记录过滤等只需要 id 的场景；不 join 用户表）。"""
        return await self.teams.list_active_member_ids(team_id)

    async def count_team_homeworks(self, team_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        """批量统计各团队作业数（后台团队视图展示用）。"""
        return await self.teams.count_team_homeworks(team_ids)

    async def get_detail(self, user: User, team_id: uuid.UUID) -> TeamDetail:
        """团队详情（成员可见；非在册成员 2003）。"""
        team = await self._team_or_404(team_id)
        # 成员判定以 team_members.active 为唯一口径，user_roles 残留不得越权查看
        if not await self.is_active_member(team.id, user.id):
            raise APIError(AUTH_FORBIDDEN, "非团队成员", 403)
        codes = set(await self.roles.get_team_role_codes(user.id, team.id))
        my_role = (
            RoleLevel.CREATOR
            if self._is_creator(team, user.id)
            else (team_level(codes) or RoleLevel.MEMBER)
        )
        count = await self.teams.count_active_members_by_team([team.id])
        org_name = None
        if team.org_id is not None:
            org = await self.db.get(Organization, team.org_id)
            org_name = org.name if org is not None else None
        return TeamDetail(
            id=team.id,
            name=team.name,
            description=team.description,
            avatar_url=team.avatar_url,
            created_at=team.created_at,
            visibility=TeamVisibility(team.visibility),
            member_count=count.get(team.id, 0),
            my_role=my_role,
            creator_id=team.creator_id,
            status=TeamStatus(team.status),
            disbanded_at=team.disbanded_at,
            org_id=team.org_id,
            org_name=org_name,
        )

    async def list_my_teams(
        self, user: User, page: int, page_size: int, keyword: str | None = None
    ) -> tuple[list[TeamSummary], int]:
        """我的团队列表（在册成员，创建时间倒序；带成员数与我的角色；keyword 模糊匹配团队名称）。"""
        rows, total = await self.teams.list_teams_of_user(user.id, page, page_size, keyword)
        return await self._summarize_member_rows(rows, user), total

    async def list_public_teams(
        self,
        user: User | None,
        page: int,
        page_size: int,
        keyword: str | None = None,
        mine: bool = False,
    ) -> tuple[list[TeamSummary], int]:
        """团队中心列表（docs/contracts.md §6）。

        - 默认：仅公开在册团队（创建时间倒序），匿名可看；私有团队不出现在任何公开列表
        - mine=true（须登录）：我在册的团队（公开 + 私有，含我创建的）——「我的团队」勾选
        - my_role：在册成员带角色；公开团队非成员视图为 None
        """
        if mine:
            if user is None:
                raise APIError(AUTH_NOT_LOGGED_IN, "查看我的团队需要登录", 401)
            rows, total = await self.teams.list_teams_of_user(
                user.id, page, page_size, keyword
            )
            return await self._summarize_member_rows(rows, user), total
        rows, total = await self.teams.list_public(page, page_size, keyword=keyword)
        counts = await self.teams.count_active_members_by_team([t.id for t in rows])

        # 成员判定以 team_members.active 为唯一口径（与 get_detail 权限校验一致）；
        # user_roles 角色行仅用于细化角色层级——两者混用时角色残留会让卡片显示
        # 「成员」而详情 2003，且申请按钮被隐藏，用户无法重新加入（回归修复）
        member_team_ids: set[uuid.UUID] = set()
        role_map: dict[uuid.UUID, set[str]] = {}
        if user is not None and rows:
            team_ids = [t.id for t in rows]
            member_team_ids = await self.teams.active_member_team_ids(user.id, team_ids)
            role_map = await self.roles.get_team_roles_for_teams(user.id, team_ids)
        return to_summaries(rows, counts, role_map, user=user, member_team_ids=member_team_ids), total

    async def admin_list_teams(
        self,
        page: int,
        page_size: int,
        keyword: str | None = None,
        status: TeamStatus | None = None,
        *,
        org_name: str | None = None,
    ) -> tuple[list[TeamAdminSummary], int]:
        """团队管理列表（admin 全量，含已解散）：成员数 / 创建人昵称 / 状态。"""
        rows, total = await self.teams.list_all(
            page, page_size, keyword=keyword, status=status, org_name=org_name,
        )
        counts = await self.teams.count_active_members_by_team([team.id for team, _ in rows])
        return [
            TeamAdminSummary(
                id=team.id,
                name=team.name,
                description=team.description,
                avatar_url=team.avatar_url,
                created_at=team.created_at,
                visibility=TeamVisibility(team.visibility),
                member_count=counts.get(team.id, 0),
                my_role=None,
                status=TeamStatus(team.status),
                creator_id=team.creator_id,
                creator_nickname=nickname,
            )
            for team, nickname in rows
        ], total

    async def admin_get_detail(self, team_id: uuid.UUID) -> TeamAdminDetail:
        """团队管理详情（admin 免成员校验，含已解散团队）。"""
        team = await self._team_or_404(team_id)
        creator = await self.db.get(User, team.creator_id)
        count = await self.teams.count_active_members_by_team([team.id])
        return TeamAdminDetail(
            id=team.id,
            name=team.name,
            description=team.description,
            avatar_url=team.avatar_url,
            created_at=team.created_at,
            visibility=TeamVisibility(team.visibility),
            member_count=count.get(team.id, 0),
            my_role=None,
            creator_id=team.creator_id,
            status=TeamStatus(team.status),
            disbanded_at=team.disbanded_at,
            creator_nickname=creator.nickname if creator else None,
        )


class TeamViewCases:
    @staticmethod
    def _is_creator(team: Team, user_id: uuid.UUID) -> bool:
        return team.creator_id == user_id

    async def _summarize_member_rows(self, rows: list[Team], user: User) -> list[TeamSummary]:
        """在册成员视角的团队卡片汇总（成员数 + 我的角色）。"""
        team_ids = [t.id for t in rows]
        counts = await self.teams.count_active_members_by_team(team_ids)
        role_map = await self.roles.get_team_roles_for_teams(user.id, team_ids)
        return to_summaries(rows, counts, role_map, user=user, default_member=True)

    async def _assemble_members(
        self, team: Team, status: str | None, page: int, page_size: int, keyword: str | None = None
    ) -> tuple[list[TeamMemberOut], int]:
        """成员列表装配（成员 / 管理端视图共用）。"""
        rows, total = await self.teams.list_members(team.id, status, page, page_size, keyword)
        admin_ids = await self.roles.get_team_admin_ids(team.id)
        return [
            TeamMemberOut(
                user_id=member.user_id,
                nickname=member_user.nickname,
                avatar_url=member_user.avatar_url,
                status=TeamMemberStatus(member.status),
                joined_at=member.joined_at,
                is_creator=self._is_creator(team, member.user_id),
                is_admin=member.user_id in admin_ids,
                note=member.note,
            )
            for member, member_user in rows
        ], total