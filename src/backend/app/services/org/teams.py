from __future__ import annotations
import uuid
from app.core.exceptions import (
    APIError,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    OrgStatus,
    RoleCode,
    TeamVisibility,
)
from app.models.team import Team
from app.models.user import User
from app.schemas.org import (
    OrgTeamAssign,
)
from app.schemas.team import TeamCreate, TeamSummary
from app.services.team import summarize_teams  # 团队列表装配复用，避免同构循环


class OrgTeamCases:
    async def create_team(self, user: User, org_id: uuid.UUID, body: TeamCreate) -> TeamSummary:
        """在组织内创建团队（org_admin；创建者自动 team_creator 并写入成员记录）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level="admin")
        team = await self.teams.create(
            Team(
                name=body.name,
                description=body.description,
                avatar_url=body.avatar_url,
                visibility=body.visibility,
                creator_id=user.id,
                org_id=org.id,
            )
        )
        await self.teams.add_member(team.id, user.id)
        await self.roles.grant_team_role(user.id, team.id, RoleCode.TEAM_CREATOR)
        return TeamSummary(
            id=team.id,
            name=team.name,
            description=team.description,
            avatar_url=team.avatar_url,
            created_at=team.created_at,
            visibility=TeamVisibility(team.visibility),
            member_count=1,
            my_role="creator",
        )

    async def list_teams(
        self,
        user: User,
        org_id: uuid.UUID,
        page: int,
        page_size: int,
        keyword: str | None = None,
        status: str | None = None,
    ) -> tuple[list[TeamSummary], int]:
        """组织名下团队列表（组织成员可见；带成员数与我的团队角色）。"""
        org = await self._org_or_404(org_id)
        await self._require_org_roles(user, org.id, level="member")
        rows, total = await self.orgs.list_teams_of_org(org.id, page, page_size, keyword, status)
        counts = await self.teams.count_active_members_by_team([t.id for t in rows])
        role_map = await self.roles.get_team_roles_for_teams(user.id, [t.id for t in rows])
        return summarize_teams(rows, counts, role_map, user=user), total

    async def admin_assign_team(self, team_id: uuid.UUID, body: OrgTeamAssign) -> None:
        """存量团队指派组织（admin 迁移用；组织必须 active）。"""
        team = await self.teams.get_by_id(team_id)
        if team is None:
            raise APIError(RESOURCE_NOT_FOUND, "团队不存在", 404)
        org = await self._org_or_404(body.org_id)
        if org.status != OrgStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "组织已解散", 409)
        team.org_id = org.id
        await self.db.flush()
