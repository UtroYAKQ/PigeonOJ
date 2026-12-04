"""组织视图装配：组织摘要、计数与成员列表。"""
from __future__ import annotations
import uuid
from app.enums import (
    OrgMemberStatus,
    RoleCode,
    RoleLevel,
)
from app.models.org import Organization
from app.schemas.org import (
    OrgMemberOut,
    OrgSummary,
)

class OrgViewCases:

    @staticmethod
    def _to_summary(org: Organization, member_count: int, team_count: int, my_role: str | None) -> OrgSummary:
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

    async def _my_role(self, org: Organization, user_id: uuid.UUID) -> str | None:
        member = await self.orgs.get_active_member(org.id, user_id)
        if member is None:
            return None
        codes = set(await self.role_service.org_role_codes(user_id, org.id))
        return RoleLevel.ADMIN if RoleCode.ORG_ADMIN in codes else RoleLevel.MEMBER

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
