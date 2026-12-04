"""组织域查询与视图装配：详情 / 列表 / 成员 / 管理视图。"""
from __future__ import annotations

import uuid

from app.access import org_level
from app.enums import OrgMemberStatus, OrgStatus, RoleLevel
from app.models.org import Organization
from app.models.user import User
from app.schemas.org import (
    OrgAdminDetail,
    OrgAdminSummary,
    OrgDetail,
    OrgMemberOut,
    OrgSummary,
)


class OrgQueryCases:
    async def get_detail(self, user: User, org_id: uuid.UUID) -> OrgDetail:
        """组织详情（组织成员可见；站点 admin 免成员校验）。"""
        org = await self._org_or_404(org_id)
        await self._require_org_roles(user, org.id, level="member")
        member_counts, team_counts = await self._counts([org.id])
        return OrgDetail(
            **self._to_summary(
                org,
                member_counts.get(org.id, 0),
                team_counts.get(org.id, 0),
                await self._my_role(org, user.id),
            ).model_dump(),
            created_by=org.created_by,
            status=OrgStatus(org.status),
            disbanded_at=org.disbanded_at,
        )

    async def list_mine(
        self, user: User, page: int, page_size: int, keyword: str | None = None
    ) -> tuple[list[OrgSummary], int]:
        """我的组织列表（在册成员；带成员数 / 团队数 / 我的角色）。"""
        rows, total = await self.orgs.list_orgs_of_user(user.id, page, page_size, keyword)
        member_counts = await self.orgs.count_active_members_by_org([o.id for o in rows])
        team_counts = await self.orgs.count_active_teams_by_org([o.id for o in rows])
        role_map = await self.roles.get_org_roles_for_orgs(user.id, [o.id for o in rows])
        items = []
        for org in rows:
            codes = role_map.get(org.id, set())
            my_role = org_level(codes) or RoleLevel.MEMBER
            items.append(
                self._to_summary(
                    org,
                    member_counts.get(org.id, 0),
                    team_counts.get(org.id, 0),
                    my_role,
                )
            )
        return items, total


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
        return org_level(codes) or RoleLevel.MEMBER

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


class OrgAdminCases:
    async def admin_list(
        self,
        page: int,
        page_size: int,
        keyword: str | None = None,
        status: str | None = None,
    ) -> tuple[list[OrgAdminSummary], int]:
        """组织管理列表（admin 全量，含已解散）：成员数 / 团队数 / 创建操作人昵称 / 状态。"""
        rows, total = await self.orgs.list_all(page, page_size, keyword=keyword, status=status)
        org_ids = [org.id for org, _ in rows]
        member_counts = await self.orgs.count_active_members_by_org(org_ids)
        team_counts = await self.orgs.count_active_teams_by_org(org_ids)
        return [
            OrgAdminSummary(
                **self._to_summary(
                    org,
                    member_counts.get(org.id, 0),
                    team_counts.get(org.id, 0),
                    None,
                ).model_dump(),
                status=OrgStatus(org.status),
                creator_nickname=nickname,
            )
            for org, nickname in rows
        ], total

    async def admin_get_detail(self, org_id: uuid.UUID) -> OrgAdminDetail:
        """组织管理详情（admin 免成员校验，含已解散）。"""
        org = await self._org_or_404(org_id)
        creator = await self.db.get(User, org.created_by)
        member_counts, team_counts = await self._counts([org.id])
        return OrgAdminDetail(
            **self._to_summary(
                org,
                member_counts.get(org.id, 0),
                team_counts.get(org.id, 0),
                None,
            ).model_dump(),
            created_by=org.created_by,
            status=OrgStatus(org.status),
            disbanded_at=org.disbanded_at,
            creator_nickname=creator.nickname if creator else None,
        )