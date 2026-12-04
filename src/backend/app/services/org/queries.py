"""组织域查询：详情与我的组织列表。"""
from __future__ import annotations

import uuid

from app.enums import OrgStatus, RoleCode, RoleLevel
from app.models.user import User
from app.schemas.org import OrgDetail, OrgSummary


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
            my_role = RoleLevel.ADMIN if RoleCode.ORG_ADMIN in codes else RoleLevel.MEMBER
            items.append(
                self._to_summary(
                    org,
                    member_counts.get(org.id, 0),
                    team_counts.get(org.id, 0),
                    my_role,
                )
            )
        return items, total