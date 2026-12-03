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
    OrgMemberStatus,
    OrgStatus,
    RoleCode,
    RoleLevel,
)
from app.models.org import Organization
from app.models.user import User
from app.repositories.org import OrgRepository
from app.repositories.problem import ProblemRepository
from app.repositories.role import RoleRepository
from app.repositories.team import TeamRepository
from app.repositories.user import UserRepository
from app.schemas.org import (
    OrgMemberOut,
    OrgSummary,
)
from app.core.dependency import get_user_role_codes
from app.services.ports import ProblemDetailPort


class OrgBase:
    def __init__(self, db: AsyncSession, *, problems: ProblemDetailPort | None = None) -> None:
        self.db = db
        self.orgs = OrgRepository(db)
        self.roles = RoleRepository(db)
        self.teams = TeamRepository(db)
        self.users = UserRepository(db)
        self.problem_repo = ProblemRepository(db)
        self._problems = problems

    def _require_problems(self) -> ProblemDetailPort:
        if self._problems is None:
            raise RuntimeError("OrgService 未装配 ProblemDetailPort（请经 deps Provider 构造）")
        return self._problems

    async def _is_site_admin(self, user: User) -> bool:
        return RoleCode.ADMIN in await get_user_role_codes(self.db, user.id)

    async def _org_or_404(self, org_id: uuid.UUID) -> Organization:
        org = await self.orgs.get_by_id(org_id)
        if org is None:
            raise APIError(RESOURCE_NOT_FOUND, "组织不存在", 404)
        return org

    async def _active_org_or_error(self, org_id: uuid.UUID) -> Organization:
        org = await self._org_or_404(org_id)
        if org.status != OrgStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "组织已解散", 409)
        return org

    async def _require_org_roles(
        self, user: User, org_id: uuid.UUID, *, level: str = "admin"
    ) -> set[str]:
        """校验组织角色：level='admin' 组织管理员；'member' 任意组织角色。

        站点 admin 视同拥有全部组织管理权（docs/contracts.md §5）。
        """
        if await self._is_site_admin(user):
            return {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER}
        codes = set(await self.roles.get_org_role_codes(user.id, org_id))
        if level == RoleLevel.ADMIN:
            if RoleCode.ORG_ADMIN not in codes:
                raise APIError(AUTH_FORBIDDEN, "仅组织管理员可执行该操作", 403)
        else:
            if not ({RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER} & codes):
                raise APIError(AUTH_FORBIDDEN, "非组织成员", 403)
        return codes

    async def has_org_roles(
        self, user: User | None, org_id: uuid.UUID, *, level: str = "member"
    ) -> bool:
        """无异常版本的组织角色检查（其他模块判断组织题库可见性 / 管理权用）。"""
        if user is None:
            return False
        try:
            await self._require_org_roles(user, org_id, level=level)
        except APIError:
            return False
        return True

    async def require_roles(
        self, user: User, org_id: uuid.UUID, *, level: str = "member"
    ) -> Organization:
        """路由层组织角色门：校验组织存在（404）+ active（解散 409）+ 角色（2003）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=level)
        return org

    async def _my_role(self, org: Organization, user_id: uuid.UUID) -> str | None:
        member = await self.orgs.get_active_member(org.id, user_id)
        if member is None:
            return None
        codes = set(await self.roles.get_org_role_codes(user_id, org.id))
        return RoleLevel.ADMIN if RoleCode.ORG_ADMIN in codes else RoleLevel.MEMBER

    @staticmethod
    def _summary(org: Organization, member_count: int, team_count: int, my_role: str | None) -> OrgSummary:
        return OrgSummary(
            id=org.id,
            name=org.name,
            description=org.description,
            avatar_url=org.avatar_url,
            created_at=org.created_at,
            member_count=member_count,
            team_count=team_count,
            my_role=my_role,
        )

    async def _counts(self, org_ids: list[uuid.UUID]) -> tuple[dict, dict]:
        member_counts = await self.orgs.count_active_members_by_org(org_ids)
        team_counts = await self.orgs.count_active_teams_by_org(org_ids)
        return member_counts, team_counts

    async def _upsert_member(self, org_id: uuid.UUID, user_id: uuid.UUID, added_by: uuid.UUID) -> None:
        """写入在册成员行（委托仓储：新成员插入，历史被移出成员复活）。"""
        await self.orgs.upsert_member(org_id, user_id, added_by)

    async def _assemble_members(
        self, org: Organization, status: str | None, page: int, page_size: int, keyword: str | None = None
    ) -> tuple[list[OrgMemberOut], int]:
        rows, total = await self.orgs.list_members(org.id, status, page, page_size, keyword)
        admin_ids = await self.roles.get_org_admin_ids(org.id)
        return [
            OrgMemberOut(
                user_id=member.user_id,
                nickname=member_user.nickname,
                avatar_url=member_user.avatar_url,
                status=OrgMemberStatus(member.status),
                joined_at=member.joined_at,
                is_admin=member.user_id in admin_ids,
                note=member.note,
            )
            for member, member_user in rows
        ], total
