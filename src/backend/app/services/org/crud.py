from __future__ import annotations
import uuid
from datetime import datetime, timezone
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    OrgStatus,
    RoleCode,
    RoleLevel,
    TeamStatus,
    UserStatus,
)
from app.models.org import Organization
from app.models.user import User
from app.schemas.org import (
    OrgCreate,
    OrgDetail,
    OrgSummary,
    OrgUpdate,
)


class OrgCrudCases:
    async def create(self, user: User, body: OrgCreate) -> OrgDetail:
        """创建组织（站点 admin）：仅任命 admin_user_ids 中的初始组织管理员。

        系统管理员只负责创建与指派，不写入 org_members，也不获得组织角色。
        """
        if not await self._is_site_admin(user):
            raise APIError(AUTH_FORBIDDEN, "仅系统管理员可创建组织", 403)
        if await self.orgs.get_by_name(body.name) is not None:
            raise APIError(RESOURCE_DUPLICATE, "组织名称已存在", 409)
        admin_ids = list(dict.fromkeys(body.admin_user_ids))
        for uid in admin_ids:
            target = await self.db.get(User, uid)
            if target is None or target.status != UserStatus.ACTIVE:
                raise APIError(RESOURCE_NOT_FOUND, "任命的组织管理员不存在或不可用", 404)
        org = await self.orgs.create(
            Organization(
                name=body.name,
                description=body.description,
                avatar_url=body.avatar_url,
                created_by=user.id,
            )
        )
        for uid in admin_ids:
            await self.orgs.upsert_member(org.id, uid, added_by=user.id)
            await self.roles.grant_org_role(uid, org.id, RoleCode.ORG_ADMIN)
        return await self.admin_get_detail(org.id)

    async def get_detail(self, user: User, org_id: uuid.UUID) -> OrgDetail:
        """组织详情（组织成员可见，非成员 2003；站点 admin 免成员校验）。"""
        org = await self._org_or_404(org_id)
        if not await self.has_org_roles(user, org.id, level="member"):
            raise APIError(AUTH_FORBIDDEN, "非组织成员，无权查看", 403)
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

    async def update(self, user: User, org_id: uuid.UUID, patch: OrgUpdate) -> OrgDetail:
        """编辑组织信息（org_admin；缺省不动）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level="admin")
        if patch.name is not None and patch.name != org.name:
            if await self.orgs.get_by_name(patch.name) is not None:
                raise APIError(RESOURCE_DUPLICATE, "组织名称已存在", 409)
            org.name = patch.name
        if patch.description is not None:
            org.description = patch.description
        if patch.avatar_url is not None:
            org.avatar_url = patch.avatar_url
        await self.db.flush()
        return await self.get_detail(user, org.id)

    async def disband(self, user: User, org_id: uuid.UUID) -> None:
        """解散组织（软解散，仅站点 admin）：清理 org 授权与成员状态，题库题目归档，名下团队级联软解散。"""
        org = await self._org_or_404(org_id)
        if not await self._is_site_admin(user):
            raise APIError(AUTH_FORBIDDEN, "仅系统管理员可解散组织", 403)
        if org.status != OrgStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "组织已解散", 409)
        org.status = OrgStatus.DISBANDED
        org.disbanded_at = datetime.now(timezone.utc)
        await self.roles.revoke_all_org_roles(org.id)
        await self.orgs.remove_active_members(org.id, org.disbanded_at)
        # 组织题库题目默认归档（对齐团队解散语义）
        await self.problem_repo.archive_by_org(org.id)
        # 名下团队级联软解散（软删除）：授权全清、在册成员置 exited，
        # 避免 teams.org_id 悬挂在已解散组织上无人治理（docs/contracts.md §5）。
        team_rows = await self.teams.list_active_teams(org.id)
        for team in team_rows:
            team.status = TeamStatus.DISBANDED
            team.disbanded_at = org.disbanded_at
            await self.roles.revoke_all_team_roles(team.id)
        await self.teams.exit_active_members([t.id for t in team_rows], org.disbanded_at)
        await self.db.flush()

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
