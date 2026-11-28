"""团队域服务：创建 / 编辑 / 邀请 / 加入审批 / 成员与团队角色授权管理。

团队角色经 user_roles（scope='team'、object_id=team_id）授权（docs/contracts.md §6）；
邀请链接存 Redis `team:invite:<token>`（不可撤销、可多人使用、无一次性限制）。
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependency import is_admin
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    AUTH_NOT_LOGGED_IN,
    RESOURCE_DUPLICATE,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.core.redis import (
    TEAM_INVITE_KEY_PREFIX,
    get_redis,
    redis_get_model,
    redis_set_model,
)
from app.enums import (
    RoleCode,
    RoleLevel,
    TeamApplicationStatus,
    TeamMemberStatus,
    TeamStatus,
    TeamVisibility,
)
from app.models.team import Team, TeamMember, TeamMemberApplication
from app.models.user import Role, User, UserRole
from app.repositories.team import TeamRepository
from app.repositories.user import RoleRepository
from app.schemas.team import (
    TeamAdminDetail,
    TeamAdminFlag,
    TeamAdminSummary,
    TeamApplicationOut,
    TeamApplicationReview,
    TeamApplicationSubmit,
    TeamCreate,
    TeamDetail,
    TeamInviteCreated,
    TeamInviteResolved,
    TeamMemberNote,
    TeamMemberOut,
    TeamSummary,
    TeamUpdate,
)
from app.services.system_config import ConfigService


class TeamInvitePayload(BaseModel):
    """团队邀请链接 Redis 载荷（team:invite:<token>）。"""

    team_id: str


def summarize_teams(
    rows: list[Team],
    counts: dict[uuid.UUID, int],
    role_map: dict[uuid.UUID, set[str]],
    *,
    member_avatars: dict[uuid.UUID, list[str]] | None = None,
    user: User | None,
    member_team_ids: set[uuid.UUID] | None = None,
    default_member: bool = False,
) -> list[TeamSummary]:
    """团队列表汇总装配（组织 / 我的 / 公开列表共用，docs/contracts.md §6）。

    - member_team_ids=None：假定全部行都是查看者的在册团队（我的团队分支）
    - member_team_ids 提供时仅其中在册团队带角色，其余 my_role=None（公开列表分支）
    - default_member=True：无角色码但确认为在册时兜底「member」
    """
    items: list[TeamSummary] = []
    avatars = member_avatars or {}
    for team in rows:
        my_role: str | None = None
        if user is not None and (member_team_ids is None or team.id in member_team_ids):
            codes = role_map.get(team.id, set())
            if team.creator_id == user.id:
                my_role = RoleLevel.CREATOR
            elif RoleCode.TEAM_ADMIN in codes:
                my_role = RoleLevel.ADMIN
            elif RoleCode.TEAM_MEMBER in codes or default_member:
                my_role = RoleLevel.MEMBER
        items.append(
            TeamSummary(
                id=team.id,
                name=team.name,
                description=team.description,
                avatar_url=team.avatar_url,
                created_at=team.created_at,
                visibility=TeamVisibility(team.visibility),
                member_count=counts.get(team.id, 0),
                member_avatars=avatars.get(team.id, []),
                my_role=my_role,
            )
        )
    return items


class TeamService:
    def __init__(self, db: AsyncSession, *, config: ConfigService | None = None) -> None:
        self.db = db
        self.teams = TeamRepository(db)
        self.roles = RoleRepository(db)
        self.config = config or ConfigService(db)

    # ---------------- 权限辅助 ----------------

    async def _team_or_404(self, team_id: uuid.UUID) -> Team:
        team = await self.teams.get_by_id(team_id)
        if team is None:
            raise APIError(RESOURCE_NOT_FOUND, "团队不存在", 404)
        return team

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
        if level == RoleLevel.CREATOR:
            if RoleCode.TEAM_CREATOR not in codes:
                raise APIError(AUTH_FORBIDDEN, "仅团队创建者可执行该操作", 403)
        elif level == RoleLevel.ADMIN:
            if not ({RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN} & codes):
                raise APIError(AUTH_FORBIDDEN, "无权限管理该团队", 403)
        else:
            if not ({RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER} & codes):
                raise APIError(AUTH_FORBIDDEN, "非团队成员", 403)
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

    @staticmethod
    def _is_creator(team: Team, user_id: uuid.UUID) -> bool:
        return team.creator_id == user_id

    # ---------------- 编辑 / 详情 / 列表 ----------------
    # 团队创建已收敛到组织端点 POST /orgs/{org_id}/teams（OrgService.create_team，
    # docs/contracts.md §5）——admin/tutor 全局创建门随 tutor 下线一并移除。

    async def get_detail(self, user: User, team_id: uuid.UUID) -> TeamDetail:
        """团队详情（成员可见；非在册成员 2003）。"""
        team = await self._team_or_404(team_id)
        member = await self.teams.get_active_member(team.id, user.id)
        if member is None:
            raise APIError(AUTH_FORBIDDEN, "非团队成员，无权查看", 403)
        codes = set(await self.roles.get_team_role_codes(user.id, team.id))
        my_role = (
            RoleLevel.CREATOR
            if self._is_creator(team, user.id)
            else RoleLevel.ADMIN if RoleCode.TEAM_ADMIN in codes else RoleLevel.MEMBER
        )
        count = await self.teams.count_active_members_by_team([team.id])
        return TeamDetail(
            id=team.id,
            name=team.name,
            description=team.description,
            avatar_url=team.avatar_url,
            created_at=team.created_at,
            visibility=TeamVisibility(team.visibility),
            member_count=count.get(team.id, 0),
            my_role=my_role,
            creator_id=team.creator_id,
            status=TeamStatus(team.status),
            disbanded_at=team.disbanded_at,
        )

    async def update(self, user: User, team_id: uuid.UUID, patch: TeamUpdate) -> TeamDetail:
        """编辑团队信息（team_creator / team_admin；缺省不动）。"""
        team = await self._active_team_or_error(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        if patch.name is not None:
            team.name = patch.name
        if patch.description is not None:
            team.description = patch.description
        if patch.avatar_url is not None:
            team.avatar_url = patch.avatar_url
        if patch.visibility is not None:
            team.visibility = patch.visibility
        await self.db.flush()
        return await self.get_detail(user, team.id)

    async def list_my_teams(
        self, user: User, page: int, page_size: int, keyword: str | None = None
    ) -> tuple[list[TeamSummary], int]:
        """我的团队列表（在册成员，创建时间倒序；带成员数与我的角色；keyword 模糊匹配团队名称）。"""
        rows, total = await self.teams.list_teams_of_user(user.id, page, page_size, keyword)
        return await self._summarize_member_rows(rows, user), total

    async def _summarize_member_rows(self, rows: list[Team], user: User) -> list[TeamSummary]:
        """在册成员视角的团队卡片汇总（成员数 + 前几位成员头像 + 我的角色）。"""
        team_ids = [t.id for t in rows]
        counts = await self.teams.count_active_members_by_team(team_ids)
        avatars = await self.teams.list_member_avatars(team_ids)
        role_map = await self.roles.get_team_roles_for_teams(user.id, team_ids)
        return summarize_teams(
            rows, counts, role_map, member_avatars=avatars, user=user, default_member=True
        )

    async def list_public_teams(
        self,
        user: User | None,
        page: int,
        page_size: int,
        keyword: str | None = None,
        mine: bool = False,
    ) -> tuple[list[TeamSummary], int]:
        """团队中心列表（docs/contracts.md §6）。

        - 默认：仅公开在册团队（创建时间倒序），匿名可看；私有团队不出现在任何公开列表
        - mine=true（须登录）：我在册的团队（公开 + 私有，含我创建的）——「我的团队」勾选
        - my_role：在册成员带角色；公开团队非成员视图为 None
        """
        if mine:
            if user is None:
                raise APIError(AUTH_NOT_LOGGED_IN, "查看我的团队需要登录", 401)
            rows, total = await self.teams.list_teams_of_user(
                user.id, page, page_size, keyword
            )
            return await self._summarize_member_rows(rows, user), total
        rows, total = await self.teams.list_public(page, page_size, keyword=keyword)
        counts = await self.teams.count_active_members_by_team([t.id for t in rows])
        avatars = await self.teams.list_member_avatars([t.id for t in rows])
        # 成员判定以 team_members.active 为唯一口径（与 get_detail 权限校验一致）；
        # user_roles 角色行仅用于细化角色层级——两者混用时角色残留会让卡片显示
        # 「成员」而详情 2003，且申请按钮被隐藏，用户无法重新加入（回归修复）
        member_team_ids: set[uuid.UUID] = set()
        role_map: dict[uuid.UUID, set[str]] = {}
        if user is not None and rows:
            team_ids = [t.id for t in rows]
            member_team_ids = await self.teams.active_member_team_ids(user.id, team_ids)
            role_map = await self.roles.get_team_roles_for_teams(user.id, team_ids)
        return summarize_teams(rows, counts, role_map, member_avatars=avatars, user=user, member_team_ids=member_team_ids), total

    # ---------------- 管理端视图（admin，docs/contracts.md §6.5） ----------------

    async def admin_list_teams(
        self,
        page: int,
        page_size: int,
        keyword: str | None = None,
        status: TeamStatus | None = None,
    ) -> tuple[list[TeamAdminSummary], int]:
        """团队管理列表（admin 全量，含已解散）：成员数 / 创建人昵称 / 状态。"""
        rows, total = await self.teams.list_all(page, page_size, keyword=keyword, status=status)
        counts = await self.teams.count_active_members_by_team([team.id for team, _ in rows])
        return [
            TeamAdminSummary(
                id=team.id,
                name=team.name,
                description=team.description,
                avatar_url=team.avatar_url,
                created_at=team.created_at,
                visibility=TeamVisibility(team.visibility),
                member_count=counts.get(team.id, 0),
                my_role=None,
                status=TeamStatus(team.status),
                creator_nickname=nickname,
            )
            for team, nickname in rows
        ], total

    async def admin_get_detail(self, team_id: uuid.UUID) -> TeamAdminDetail:
        """团队管理详情（admin 免成员校验，含已解散团队）。"""
        team = await self._team_or_404(team_id)
        creator = await self.db.get(User, team.creator_id)
        count = await self.teams.count_active_members_by_team([team.id])
        return TeamAdminDetail(
            id=team.id,
            name=team.name,
            description=team.description,
            avatar_url=team.avatar_url,
            created_at=team.created_at,
            visibility=TeamVisibility(team.visibility),
            member_count=count.get(team.id, 0),
            my_role=None,
            creator_id=team.creator_id,
            status=TeamStatus(team.status),
            disbanded_at=team.disbanded_at,
            creator_nickname=creator.nickname if creator else None,
        )

    # ---------------- 邀请链接（Redis，不落库） ----------------

    async def create_invite(self, user: User, team_id: uuid.UUID) -> TeamInviteCreated:
        """生成邀请链接令牌：写 Redis `team:invite:<token>`，TTL 取配置（默认 72h）。"""
        team = await self._active_team_or_error(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        token = secrets.token_hex(32)
        hours = int(await self.config.get_value("team", "invite.expire_hours", 72))
        expires_at = datetime.now(timezone.utc) + timedelta(hours=hours)
        await redis_set_model(
            f"{TEAM_INVITE_KEY_PREFIX}{token}",
            TeamInvitePayload(team_id=str(team.id)),
            max(hours * 3600, 1),
        )
        return TeamInviteCreated(token=token, expires_at=expires_at)

    async def resolve_invite(self, token: str) -> TeamInviteResolved:
        """解析邀请链接（public）：返回团队与有效期；无效 / 过期 3001，团队解散 3002。"""
        payload = await redis_get_model(f"{TEAM_INVITE_KEY_PREFIX}{token}", TeamInvitePayload)
        if payload is None:
            raise APIError(RESOURCE_NOT_FOUND, "邀请链接无效或已过期", 404)
        team = await self.teams.get_by_id(uuid.UUID(payload.team_id))
        if team is None or team.status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        ttl = int(await get_redis().ttl(f"{TEAM_INVITE_KEY_PREFIX}{token}"))
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(ttl, 1))
        return TeamInviteResolved(
            team_id=team.id, team_name=team.name, avatar_url=team.avatar_url, expires_at=expires_at
        )

    # ---------------- 加入申请 / 审批 ----------------

    async def submit_application(self, user: User, team_id: uuid.UUID, body: TeamApplicationSubmit) -> None:
        """提交加入申请：公开团队可直接申请；私有团队须凭邀请链接（invite_token 必带且有效）；
        已入队或已有 pending 申请返回 3003。"""
        team = await self._active_team_or_error(team_id)
        if await self.teams.get_active_member(team.id, user.id) is not None:
            raise APIError(RESOURCE_DUPLICATE, "已是该团队成员", 409)
        if await self.teams.get_pending_application(team.id, user.id) is not None:
            raise APIError(RESOURCE_DUPLICATE, "已有待处理的加入申请", 409)
        invite_token = body.invite_token
        if TeamVisibility(team.visibility) == TeamVisibility.PRIVATE and not invite_token:
            raise APIError(AUTH_FORBIDDEN, "私有团队仅可通过邀请链接申请加入", 403)
        if invite_token:
            payload = await redis_get_model(
                f"{TEAM_INVITE_KEY_PREFIX}{invite_token}", TeamInvitePayload
            )
            if payload is None or payload.team_id != str(team.id):
                raise APIError(RESOURCE_NOT_FOUND, "邀请链接无效或已过期", 404)
        self.db.add(
            TeamMemberApplication(team_id=team.id, user_id=user.id, invite_token=invite_token)
        )
        await self.db.flush()

    async def list_applications(
        self, user: User, team_id: uuid.UUID, status: str | None, page: int, page_size: int
    ) -> tuple[list[TeamApplicationOut], int]:
        """申请列表（team_creator / team_admin；status 缺省 = pending）。"""
        team = await self._team_or_404(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        rows, total = await self.teams.list_applications(team.id, status, page, page_size)
        return [
            TeamApplicationOut(
                id=application.id,
                team_id=application.team_id,
                user_id=application.user_id,
                nickname=applicant.nickname,
                invite_token=application.invite_token,
                status=TeamApplicationStatus(application.status),
                applied_at=application.applied_at,
                reviewed_by=application.reviewed_by,
                reviewed_at=application.reviewed_at,
            )
            for application, applicant in rows
        ], total

    async def review_application(
        self, user: User, team_id: uuid.UUID, application_id: uuid.UUID, body: TeamApplicationReview
    ) -> None:
        """审批申请：通过 → 写在册成员 + team_member 授权；拒绝 → 仅记录状态（流程 3）。"""
        team = await self._team_or_404(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        application = await self.teams.get_application(application_id)
        if application is None or application.team_id != team.id:
            raise APIError(RESOURCE_NOT_FOUND, "申请不存在", 404)
        if application.status != TeamApplicationStatus.PENDING:
            raise APIError(RESOURCE_STATE_CONFLICT, "该申请已处理", 409)
        application.status = (
            TeamApplicationStatus.APPROVED if body.approve else TeamApplicationStatus.REJECTED
        )
        application.reviewed_by = user.id
        application.reviewed_at = datetime.now(timezone.utc)
        if body.approve:
            if await self.teams.get_active_member(team.id, application.user_id) is None:
                self.db.add(
                    TeamMember(team_id=team.id, user_id=application.user_id, status=TeamMemberStatus.ACTIVE)
                )
            await self.roles.grant_team_role(application.user_id, team.id, RoleCode.TEAM_MEMBER)
        await self.db.flush()

    # ---------------- 成员管理 ----------------

    async def list_members(
        self,
        user: User,
        team_id: uuid.UUID,
        status: str | None,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[TeamMemberOut], int]:
        """成员列表（团队任意角色可查，docs/contracts.md §6；带创建者 / 管理员标记）。"""
        team = await self._team_or_404(team_id)
        await self._require_team_roles(user, team.id, level="member")
        return await self._assemble_members(team, status, page, page_size, keyword)

    async def admin_list_members(
        self,
        team_id: uuid.UUID,
        status: str | None,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[TeamMemberOut], int]:
        """成员列表（admin 管理视图，免团队成员校验）。"""
        team = await self._team_or_404(team_id)
        return await self._assemble_members(team, status, page, page_size, keyword)

    async def _assemble_members(
        self, team: Team, status: str | None, page: int, page_size: int, keyword: str | None = None
    ) -> tuple[list[TeamMemberOut], int]:
        """成员列表装配（成员 / 管理端视图共用）。"""
        rows, total = await self.teams.list_members(team.id, status, page, page_size, keyword)
        admin_ids = await self._team_admin_ids(team.id)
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

    async def _team_admin_ids(self, team_id: uuid.UUID) -> set[uuid.UUID]:
        """拥有 team_admin 授权的用户 id 集合。"""
        from sqlalchemy import select

        stmt = (
            select(UserRole.user_id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.scope == "team",
                UserRole.object_id == team_id,
                Role.code == RoleCode.TEAM_ADMIN,
            )
        )
        return {row for row in (await self.db.execute(stmt)).scalars()}

    async def set_admin(self, user: User, team_id: uuid.UUID, target_uid: uuid.UUID, body: TeamAdminFlag) -> None:
        """分配 / 取消团队管理员（创建者或站点 admin；分配即写授权，取消即删除）。

        站点 admin 兜底（治理逃生门）：创建者不可转移且不可退出，账号缺失时
        团队将无人能任命管理员——admin 可代执行，避免孤儿团队（docs/contracts.md §6）。
        """
        team = await self._team_or_404(team_id)
        if not await is_admin(self.db, user):
            await self._require_team_roles(user, team.id, level="creator")
        if target_uid == team.creator_id:
            raise APIError(AUTH_FORBIDDEN, "创建者无需分配管理员", 403)
        member = await self.teams.get_active_member(team.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        if body.is_admin:
            await self.roles.grant_team_role(target_uid, team.id, RoleCode.TEAM_ADMIN)
        else:
            await self.roles.revoke_team_roles(target_uid, team.id, {RoleCode.TEAM_ADMIN})

    async def set_member_note(
        self, user: User, team_id: uuid.UUID, target_uid: uuid.UUID, body: TeamMemberNote
    ) -> None:
        """设置成员备注：本人可备注自己；团队创建者 / 管理员可备注任意成员。

        空串 / 空白视为清除备注（note 置 NULL）；备注只影响展示，无任何权限语义。
        """
        team = await self._team_or_404(team_id)
        if target_uid != user.id:
            await self._require_team_roles(user, team.id, level="admin")
        member = await self.teams.get_active_member(team.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        member.note = (body.note or "").strip() or None

    async def kick(self, user: User, team_id: uuid.UUID, target_uid: uuid.UUID) -> None:
        """踢出成员（team_creator / team_admin；清理成员状态与团队授权）。

        不可移除创建者（只能解散）；不可移除自己——退出走 exit 通道，
        避免 kicked 状态语义污染与授权误清（bugfix：管理员可自踢）。
        """
        team = await self._team_or_404(team_id)
        await self._require_team_roles(user, team.id, level="admin")
        if target_uid == user.id:
            raise APIError(AUTH_FORBIDDEN, "不能移除自己，请使用退出团队", 403)
        if target_uid == team.creator_id:
            raise APIError(AUTH_FORBIDDEN, "不能移除团队创建者", 403)
        member = await self.teams.get_active_member(team.id, target_uid)
        if member is None:
            raise APIError(RESOURCE_NOT_FOUND, "成员不存在", 404)
        member.status = TeamMemberStatus.KICKED
        member.left_at = datetime.now(timezone.utc)
        await self.roles.revoke_team_roles(target_uid, team.id, {RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER})

    async def exit(self, user: User, team_id: uuid.UUID) -> None:
        """主动退出（成员本人；创建者不可退出，只能解散）。"""
        team = await self._team_or_404(team_id)
        if self._is_creator(team, user.id):
            raise APIError(AUTH_FORBIDDEN, "创建者不可退出团队，请解散团队", 403)
        member = await self.teams.get_active_member(team.id, user.id)
        if member is None:
            raise APIError(AUTH_FORBIDDEN, "非团队成员", 403)
        member.status = TeamMemberStatus.EXITED
        member.left_at = datetime.now(timezone.utc)
        await self.roles.revoke_team_roles(user.id, team.id, {RoleCode.TEAM_ADMIN, RoleCode.TEAM_MEMBER})

    async def disband(self, user: User, team_id: uuid.UUID) -> None:
        """解散团队（软解散，创建者或站点 admin 兜底）：清理全部团队授权与成员状态（数据所有权节）。"""
        team = await self._team_or_404(team_id)
        if not await is_admin(self.db, user):
            await self._require_team_roles(user, team.id, level="creator")
        if team.status != TeamStatus.ACTIVE:
            raise APIError(RESOURCE_STATE_CONFLICT, "团队已解散", 409)
        team.status = TeamStatus.DISBANDED
        team.disbanded_at = datetime.now(timezone.utc)
        await self.roles.revoke_all_team_roles(team.id)
        from sqlalchemy import select

        members = list(
            (
                await self.db.execute(
                    select(TeamMember).where(
                        TeamMember.team_id == team.id,
                        TeamMember.status == TeamMemberStatus.ACTIVE,
                    )
                )
            ).scalars()
        )
        for member in members:
            member.status = TeamMemberStatus.EXITED
            member.left_at = team.disbanded_at
        await self.db.flush()
