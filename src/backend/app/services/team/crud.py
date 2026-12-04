from __future__ import annotations
import uuid
from datetime import datetime, timezone
from app.access import Actor
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    AUTH_NOT_LOGGED_IN,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    RoleCode,
    RoleLevel,
    TeamStatus,
    TeamVisibility,
)
from app.models.user import User
from app.schemas.team import (
    TeamAdminDetail,
    TeamAdminSummary,
    TeamDetail,
    TeamSummary,
    TeamUpdate,
)
from app.services.team.summary import to_summaries


class TeamCrudCases:
    async def get_detail(self, user: User, team_id: uuid.UUID) -> TeamDetail:
        """团队详情（成员可见；非在册成员 2003）。"""
        team = await self._team_or_404(team_id)
        member = await self.teams.get_active_member(team.id, user.id)
        if member is None:
            raise APIError(AUTH_FORBIDDEN, "非团队成员，无权查看", 403)
        codes = set(await self.roles.get_team_role_codes(user.id, team.id))
        my_role = (
            RoleLevel.CREATOR
            if self._is_creator(team, user.id)
            else RoleLevel.ADMIN if RoleCode.TEAM_ADMIN in codes else RoleLevel.MEMBER
        )
        count = await self.teams.count_active_members_by_team([team.id])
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
        )

    async def update(self, user: User, team_id: uuid.UUID, patch: TeamUpdate) -> TeamDetail:
        """编辑团队信息（team_creator / team_admin；缺省不动）。"""
        team = await self._active_team_or_error(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        if patch.name is not None:
            team.name = patch.name
        if patch.description is not None:
            team.description = patch.description
        if patch.avatar_url is not None:
            team.avatar_url = patch.avatar_url
        if patch.visibility is not None:
            team.visibility = patch.visibility
        await self.db.flush()
        return await self.get_detail(user, team.id)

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
    ) -> tuple[list[TeamAdminSummary], int]:
        """团队管理列表（admin 全量，含已解散）：成员数 / 创建人昵称 / 状态。"""
        rows, total = await self.teams.list_all(page, page_size, keyword=keyword, status=status)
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

    async def disband(self, user: User, team_id: uuid.UUID) -> None:
        """解散团队（软解散，创建者或站点 admin 兜底）：清理全部团队授权与成员状态（数据所有权节）。"""
        team = await self._team_or_404(team_id)
        if not (await Actor.load(user, global_roles=self.role_service)).is_admin:
            await self._require_team_roles(user, team.id, level="creator")
        if team.status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        team.status = TeamStatus.DISBANDED
        team.disbanded_at = datetime.now(timezone.utc)
        await self.roles.revoke_all_team_roles(team.id)
        await self.teams.exit_active_members([team.id], team.disbanded_at)
