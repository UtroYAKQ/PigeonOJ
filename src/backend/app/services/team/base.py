from __future__ import annotations
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    RoleLevel,
    TeamMemberStatus,
    TeamStatus,
)
from app.models.team import Team
from app.models.user import User
from app.repositories.team import TeamRepository
from app.repositories.role import RoleRepository
from app.schemas.team import (
    TeamMemberOut,
    TeamSummary,
)
from app.services.roles import team_role_allows
from app.services.system_config import ConfigService
from app.services.team.common import (
    summarize_teams,
)


class TeamBase:
    def __init__(self, db: AsyncSession, *, config: ConfigService | None = None) -> None:
        self.db = db
        self.teams = TeamRepository(db)
        self.roles = RoleRepository(db)
        self.config = config or ConfigService(db)

    async def _team_or_404(self, team_id: uuid.UUID) -> Team:
        team = await self.teams.get_by_id(team_id)
        if team is None:
            raise APIError(RESOURCE_NOT_FOUND, "团队不存在", 404)
        return team

    async def get_team_or_404(self, team_id: uuid.UUID) -> Team:
        """跨上下文只读入口：按 id 取团队，不存在 404。"""
        return await self._team_or_404(team_id)

    async def _active_team_or_error(self, team_id: uuid.UUID) -> Team:
        team = await self._team_or_404(team_id)
        if team.status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        return team

    async def _require_team_roles(
        self, user: User, team_id: uuid.UUID, *, level: str = "admin"
    ) -> set[str]:
        """校验团队角色：level='creator' 仅创建者；'admin' 创建者 / 管理员；
        'member' 任意团队角色（creator ⊇ admin ⊇ member）。"""
        codes = set(await self.roles.get_team_role_codes(user.id, team_id))
        if not team_role_allows(codes, level):
            message = {
                RoleLevel.CREATOR: "仅团队创建者可执行该操作",
                RoleLevel.ADMIN: "无权限管理该团队",
            }.get(level, "非团队成员")
            raise APIError(AUTH_FORBIDDEN, message, 403)
        return codes

    async def has_team_roles(
        self, user: User | None, team_id: uuid.UUID, *, level: str = "member"
    ) -> bool:
        """无异常版本的角色检查（其他模块判断团队可见性 / 管理权用）：匿名恒 False。"""
        if user is None:
            return False
        try:
            await self._require_team_roles(user, team_id, level=level)
        except APIError:
            return False
        return True

    async def team_role_codes(
        self, user_id: uuid.UUID, team_id: uuid.UUID
    ) -> list[str]:
        return await self.roles.get_team_role_codes(user_id, team_id)

    @staticmethod
    def _is_creator(team: Team, user_id: uuid.UUID) -> bool:
        return team.creator_id == user_id

    async def _summarize_member_rows(self, rows: list[Team], user: User) -> list[TeamSummary]:
        """在册成员视角的团队卡片汇总（成员数 + 我的角色）。"""
        team_ids = [t.id for t in rows]
        counts = await self.teams.count_active_members_by_team(team_ids)
        role_map = await self.roles.get_team_roles_for_teams(user.id, team_ids)
        return summarize_teams(rows, counts, role_map, user=user, default_member=True)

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

