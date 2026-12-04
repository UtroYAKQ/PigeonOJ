"""团队视图装配：卡片汇总与成员列表。"""
from __future__ import annotations
import uuid
from app.enums import (
    TeamMemberStatus,
)
from app.models.team import Team
from app.models.user import User
from app.schemas.team import (
    TeamMemberOut,
    TeamSummary,
)
from app.services.team.summary import to_summaries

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
