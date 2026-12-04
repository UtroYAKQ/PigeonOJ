from __future__ import annotations
import uuid
from app.enums import (
    OrgStatus,
)
from app.models.user import User
from app.schemas.org import (
    OrgAdminDetail,
    OrgAdminSummary,
)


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
