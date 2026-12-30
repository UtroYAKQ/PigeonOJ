"""组织域写操作与组织题库：创建 / 编辑 / 解散 / 成员 / 团队 / 题库。"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.access import team_level
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    ORG_LAST_ADMIN,
    ORG_LAST_MEMBER,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    OrgMemberStatus,
    OrgStatus,
    ProblemSetStatus,
    RoleCode,
    RoleLevel,
    TeamStatus,
    TeamVisibility,
    UserStatus,
)
from app.models.org import Organization
from app.models.team import Team
from app.models.user import User
from app.schemas.org import (
    OrgAdminFlag,
    OrgCreate,
    OrgDetail,
    OrgMemberAdd,
    OrgMemberCandidateOut,
    OrgMemberNote,
    OrgMemberOut,
    OrgTeamAssign,
    OrgUpdate,
)
from app.schemas.problem import ProblemCreate, ProblemDetail, TeamProblemSummary
from app.schemas.problem_set import (
    OrgProblemSetCreate,
    ProblemSetDetail,
    ProblemSetItemsArrange,
    ProblemSetItemsUpdate,
    ProblemSetSummary,
    ProblemSetUpdate,
)
from app.schemas.team import TeamCreate, TeamSummary
from app.services.team import to_summaries
from app.utils.validation import validate_email


class OrgCrudCases:
    async def create(self, user: User, body: OrgCreate) -> OrgDetail:
        """创建组织（站点 admin）：仅任命 admin_user_ids 中的初始组织管理员。

        系统管理员只负责创建与指派，不写入 org_members，也不获得组织角色。
        """
        await self.require_site_admin(user)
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
        await self.require_site_admin(user)
        if org.status != OrgStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "组织已解散", 409)
        org.status = OrgStatus.DISBANDED
        org.disbanded_at = datetime.now(timezone.utc)
        await self.roles.revoke_all_org_roles(org.id)
        await self.orgs.remove_active_members(org.id, org.disbanded_at)
        # 组织题库题目默认归档（对齐团队解散语义）
        await self.problem_repo.archive_by_org(org.id)
        # 组织预设题单统一下线（不物理删除；团队已导入的快照不受影响）
        await self._require_problem_sets().archive_by_org(org.id)
        # 名下团队级联软解散（软删除）：授权全清、在册成员置 exited，
        # 避免 teams.org_id 悬挂在已解散组织上无人治理（docs/contracts.md §5）。
        team_rows = await self.teams.list_active_teams(org.id)
        for team in team_rows:
            team.status = TeamStatus.DISBANDED
            team.disbanded_at = org.disbanded_at
            await self.roles.revoke_all_team_roles(team.id)
        await self.teams.exit_active_members([t.id for t in team_rows], org.disbanded_at)
        await self.db.flush()


class OrgMemberCases:
    async def list_members(
        self,
        user: User,
        org_id: uuid.UUID,
        status: str | None,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[OrgMemberOut], int]:
        """成员列表（组织任意角色可查；站点 admin 免校验）。"""
        org = await self._org_or_404(org_id)
        await self._require_org_roles(user, org.id, level="member")
        return await self._assemble_members(org, status, page, page_size, keyword)

    async def admin_list_members(
        self,
        org_id: uuid.UUID,
        status: str | None,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[OrgMemberOut], int]:
        """成员列表（admin 管理视图，免成员校验）。"""
        org = await self._org_or_404(org_id)
        return await self._assemble_members(org, status, page, page_size, keyword)

    async def lookup_member_candidate(
        self, user: User, org_id: uuid.UUID, email: str
    ) -> list[OrgMemberCandidateOut]:
        """按邮箱精确查找可添加的组织成员（org_admin / 站点 admin；仅 active 用户）。

        只做邮箱精确匹配并返回最小公开字段，避免变成可枚举的模糊用户搜索。
        """
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level="admin")
        normalized = validate_email(email)
        target = await self.users.get_active_by_email(normalized)
        if target is None:
            return []
        member = await self.orgs.get_active_member(org.id, target.id)
        return [
            OrgMemberCandidateOut(
                id=target.id,
                email=target.email,
                nickname=target.nickname,
                avatar_url=target.avatar_url,
                is_member=member is not None,
            )
        ]

    async def add_members(self, user: User, org_id: uuid.UUID, body: OrgMemberAdd) -> None:
        """直接添加成员（org_admin 拉人，可批量；已在册跳过；激活组织成员授权）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level="admin")
        user_ids = list(dict.fromkeys(body.user_ids))
        active_ids = await self.users.list_active_ids(user_ids)
        missing = [uid for uid in user_ids if uid not in active_ids]
        if missing:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在或不可用", 404)
        await self.orgs.upsert_members(org.id, user_ids, added_by=user.id)
        await self.roles.grant_org_roles(user_ids, org.id, RoleCode.ORG_MEMBER)

    async def remove_member(self, user: User, org_id: uuid.UUID, target_uid: uuid.UUID) -> None:
        """移出成员（org_admin；清理成员状态与组织授权；最后一名 org_admin 3004 / 成员 3005）。"""
        org = await self._org_or_404(org_id)
        await self._require_org_roles(user, org.id, level="admin")
        if target_uid == user.id:
            raise APIError(AUTH_FORBIDDEN, "不能移除自己", 403)
        member = await self.orgs.get_active_member(org.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        # 行锁组织：最后一名管理员 / 成员判定与撤销必须串行，避免并发互删留下空组织
        await self.orgs.get_by_id_for_update(org.id)
        codes = set(await self.roles.get_org_role_codes(target_uid, org.id))
        if RoleCode.ORG_ADMIN in codes and await self.roles.count_org_admins(org.id, exclude_user_id=target_uid) == 0:
            raise APIError(ORG_LAST_ADMIN, "组织至少保留一名管理员", 409)
        if await self.orgs.count_active_members(org.id, exclude_user_id=target_uid) == 0:
            raise APIError(ORG_LAST_MEMBER, "组织至少保留一名成员", 409)
        member.status = OrgMemberStatus.REMOVED
        member.left_at = datetime.now(timezone.utc)
        await self.roles.revoke_org_roles(target_uid, org.id, {RoleCode.ORG_ADMIN, RoleCode.ORG_MEMBER})

    async def set_admin(
        self, user: User, org_id: uuid.UUID, target_uid: uuid.UUID, body: OrgAdminFlag
    ) -> None:
        """授予 / 撤销组织管理员（org_admin 或站点 admin；最后一名 3004）。

        自我撤销保护：org_admin 不得撤销自己的管理员身份（避免误操作后失去管理权，
        需由其他组织管理员或站点 admin 代执行）；站点 admin 例外，可对任意成员执行
        （治理逃生门，与 teams 模块 creator 保护同语义，docs/contracts.md §5）。
        """
        org = await self._org_or_404(org_id)
        await self._require_org_roles(user, org.id, level="admin")
        member = await self.orgs.get_active_member(org.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        if target_uid == user.id and not await self._is_site_admin(user):
            raise APIError(AUTH_FORBIDDEN, "不能撤销自己的组织管理员身份", 403)
        # 行锁组织：撤销最后一名管理员的判定与撤销必须串行
        await self.orgs.get_by_id_for_update(org.id)
        if body.is_admin:
            await self.roles.grant_org_role(target_uid, org.id, RoleCode.ORG_ADMIN)
        else:
            if await self.roles.count_org_admins(org.id, exclude_user_id=target_uid) == 0:
                raise APIError(ORG_LAST_ADMIN, "组织至少保留一名管理员", 409)
            await self.roles.revoke_org_roles(target_uid, org.id, {RoleCode.ORG_ADMIN})

    async def set_member_note(
        self, user: User, org_id: uuid.UUID, target_uid: uuid.UUID, body: OrgMemberNote
    ) -> None:
        """设置成员备注：本人可备注自己；org_admin 可备注任意成员；空串 = 清除。"""
        org = await self._org_or_404(org_id)
        if target_uid != user.id:
            await self._require_org_roles(user, org.id, level="admin")
        member = await self.orgs.get_active_member(org.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        member.note = (body.note or "").strip() or None


class OrgProblemCases:
    async def list_problems(
        self,
        user: User,
        org_id: uuid.UUID,
        *,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[TeamProblemSummary], int]:
        """组织题库列表（组织成员门 + 题库上下文装配）：management 视图回填待复验标记。"""
        await self.require_roles(user, org_id, level=RoleLevel.MEMBER)
        problems = self._require_problems()
        rows, total = await problems.list_org_problems(
            org_id, keyword=keyword, status=status, page=page, page_size=page_size
        )
        items = [TeamProblemSummary.model_validate(row) for row in rows]
        flags = await problems.verification_flags([row.id for row in rows])
        for item in items:
            item.needs_reverification = flags.get(item.id, False)
        await problems.attach_counters(items)
        await problems.attach_tags(items)
        await problems.attach_solve_status(items, user)
        return items, total

    async def create_problem(
        self, user: User, org_id: uuid.UUID, body: ProblemCreate
    ) -> TeamProblemSummary:
        """组织题库直建题目（org_member）：visibility 恒 org_visible，owner_id 为创建人署名。"""
        await self.require_roles(user, org_id, level=RoleLevel.MEMBER)
        problems = self._require_problems()
        problem = await problems.create(user, body, org_id=org_id)
        item = TeamProblemSummary.model_validate(problem)
        await problems.attach_counters([item])
        await problems.attach_tags([item])
        return item

    async def get_problem(
        self, user: User, org_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemDetail:
        """组织题目详情（组织上下文统一入口）：归属校验后复用题库详情装配。

        必须返回完整 `ProblemDetail`（含 can_manage / 样例 / 标签 / 官方题解），
        否则前端编辑页无法通过 can_manage 判定，会把可编辑的组织题误判为无权限。
        """
        await self.require_roles(user, org_id, level=RoleLevel.MEMBER)
        return await self._require_problems().get_org_problem_detail(org_id, problem_id, user)


class OrgProblemSetCases:
    """组织预设题单（组织封闭空间模板）：成员可见，管理员管理；供团队一键导入。"""

    async def list_problem_sets(
        self,
        user: User,
        org_id: uuid.UUID,
        *,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[ProblemSetSummary], int]:
        """组织题单列表（组织成员门）；已下线仅组织管理员可见。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.MEMBER)
        admin_view = await self.has_org_roles(user, org.id, level=RoleLevel.ADMIN)
        if not admin_view and status not in (None, ProblemSetStatus.ACTIVE):
            status = None
        return await self._require_problem_sets().list_org(
            org_id=org.id,
            keyword=keyword,
            status=status,
            page=page,
            page_size=page_size,

        )

    async def create_problem_set(
        self, user: User, org_id: uuid.UUID, body: OrgProblemSetCreate
    ) -> ProblemSetSummary:
        """创建组织预设题单（org_admin；站点 admin 同权）：可见性恒 org_visible。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.ADMIN)
        return await self._require_problem_sets().create_for_org(user, org.id, body)

    async def get_problem_set_detail(
        self,
        user: User,
        org_id: uuid.UUID,
        set_id: uuid.UUID,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> ProblemSetDetail:
        """组织题单详情（组织成员门 + 归属校验；题目列表分页）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.MEMBER)
        return await self._require_problem_sets().get_org_detail(
            org.id, set_id, user, page=page, page_size=page_size
        )

    async def update_problem_set(
        self, user: User, org_id: uuid.UUID, set_id: uuid.UUID, body: ProblemSetUpdate
    ) -> ProblemSetSummary:
        """编辑组织题单元信息（org_admin；缺省不动）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.ADMIN)
        return await self._require_problem_sets().update(set_id, user, body)

    async def replace_problem_set_items(
        self, user: User, org_id: uuid.UUID, set_id: uuid.UUID, body: ProblemSetItemsUpdate
    ) -> None:
        """编排组织题单题目（org_admin；候选=本组织题 ∪ 全站公开题）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.ADMIN)
        await self._require_problem_sets().replace_items(set_id, user, body)

    async def arrange_problem_set_items(
        self,
        user: User,
        org_id: uuid.UUID,
        set_id: uuid.UUID,
        body: ProblemSetItemsArrange,
    ) -> None:
        """编排组织题单：按页整页批量提交（org_admin；统一保存）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.ADMIN)
        await self._require_problem_sets().arrange_page(set_id, user, body)

    async def add_problem_set_item(
        self, user: User, org_id: uuid.UUID, set_id: uuid.UUID, problem_id: uuid.UUID
    ) -> None:
        """增量编排：向组织题单末尾添加单题（org_admin）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.ADMIN)
        await self._require_problem_sets().add_item(set_id, user, problem_id)

    async def remove_problem_set_item(
        self, user: User, org_id: uuid.UUID, set_id: uuid.UUID, problem_id: uuid.UUID
    ) -> None:
        """增量编排：从组织题单移除单题（org_admin）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.ADMIN)
        await self._require_problem_sets().remove_item(set_id, user, problem_id)

    async def move_problem_set_item(
        self,
        user: User,
        org_id: uuid.UUID,
        set_id: uuid.UUID,
        problem_id: uuid.UUID,
        position: int,
    ) -> None:
        """增量编排：移动组织题单内单题位置（org_admin）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.ADMIN)
        await self._require_problem_sets().move_item(set_id, user, problem_id, position)

    async def list_arrangeable_problems(
        self,
        user: User,
        org_id: uuid.UUID,
        *,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[TeamProblemSummary], int]:
        """组织题单编排候选搜索（org_admin）：已发布 +（本组织题 ∪ 全站公开题）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.ADMIN)
        rows, total = await self.problem_repo.list_org_arrangeable_search(
            org.id, keyword=keyword, page=page, page_size=page_size
        )
        return [TeamProblemSummary.model_validate(row) for row in rows], total

    async def archive_problem_set(
        self, user: User, org_id: uuid.UUID, set_id: uuid.UUID
    ) -> ProblemSetSummary:
        """下线组织题单（org_admin；不做物理删除）。"""
        org = await self._active_org_or_error(org_id)
        await self._require_org_roles(user, org.id, level=RoleLevel.ADMIN)
        return await self._require_problem_sets().archive(set_id, user)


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
        pending = await self.teams.count_pending_applications_by_team([
            tid for tid, codes in role_map.items()
            if team_level(codes) in {RoleLevel.CREATOR, RoleLevel.ADMIN}
        ])
        return to_summaries(rows, counts, role_map, pending), total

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