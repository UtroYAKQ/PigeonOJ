"""角色仓储：Role / UserRole 数据访问（全局 / 团队 / 组织作用域）。"""
from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import RoleCode, TeamMemberStatus, TeamStatus, UserRoleScope
from app.models.team import Team, TeamMember
from app.models.user import Role, UserRole


class RoleRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_code(self, code: str) -> Role | None:
        stmt = select(Role).where(Role.code == code)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def get_global_role_codes(self, user_id: uuid.UUID) -> list[str]:
        """读取用户全局角色 code 列表（scope='global'、object_id IS NULL）。"""
        stmt = (
            select(Role.code)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user_id, UserRole.scope == UserRoleScope.GLOBAL, UserRole.object_id.is_(None))
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def get_global_role_codes_for_users(self, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
        """批量读取多个用户的全局角色（管理列表一次查询，避免 N+1）。"""
        if not user_ids:
            return {}
        stmt = (
            select(UserRole.user_id, Role.code)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.user_id.in_(user_ids),
                UserRole.scope == UserRoleScope.GLOBAL,
                UserRole.object_id.is_(None),
            )
        )
        result: dict[uuid.UUID, list[str]] = {uid: [] for uid in user_ids}
        for user_id, code in (await self.db.execute(stmt)).all():
            result[user_id].append(code)
        return result

    async def replace_global_roles(self, user_id: uuid.UUID, role_ids: list[uuid.UUID]) -> None:
        """替换用户全局角色：先删后插（唯一索引兜底防重复，docs/contracts.md §12）。"""
        await self.db.execute(
            delete(UserRole).where(
                UserRole.user_id == user_id,
                UserRole.scope == UserRoleScope.GLOBAL,
                UserRole.object_id.is_(None),
            )
        )
        for role_id in role_ids:
            self.db.add(UserRole(user_id=user_id, role_id=role_id, scope=UserRoleScope.GLOBAL, object_id=None))
        await self.db.flush()

    async def grant_global_role(self, user_id: uuid.UUID, code: str) -> None:
        """授予全局角色（幂等：已存在则跳过）。"""
        role = await self.get_by_code(code)
        if role is None:
            return
        exists = (
            await self.db.execute(
                select(UserRole.id).where(
                    UserRole.user_id == user_id,
                    UserRole.role_id == role.id,
                    UserRole.scope == UserRoleScope.GLOBAL,
                    UserRole.object_id.is_(None),
                )
            )
        ).scalar_one_or_none()
        if exists is not None:
            return
        self.db.add(
            UserRole(
                user_id=user_id, role_id=role.id, scope=UserRoleScope.GLOBAL, object_id=None
            )
        )
        await self.db.flush()

    # ---- 团队作用域授权（scope='team'、object_id=team_id，docs/contracts.md §6） ----

    @staticmethod
    def active_team_roles(user_id: uuid.UUID):
        return (
            select(UserRole.object_id, Role.code)
            .join(Role, Role.id == UserRole.role_id)
            .join(Team, Team.id == UserRole.object_id)
            .join(TeamMember, TeamMember.team_id == Team.id)
            .where(
                Team.status == TeamStatus.ACTIVE,
                TeamMember.user_id == user_id,
                TeamMember.status == TeamMemberStatus.ACTIVE,
                UserRole.user_id == user_id,
                UserRole.scope == UserRoleScope.TEAM,
            )
        )

    async def get_team_role_codes(self, user_id: uuid.UUID, team_id: uuid.UUID) -> list[str]:
        """单团队和批量授权共用有效成员判定。"""
        roles = await self.get_team_roles_for_teams(user_id, [team_id])
        return list(roles[team_id])

    async def get_team_roles_for_teams(
        self, user_id: uuid.UUID, team_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, set[str]]:
        """批量读取用户在多个团队的角色（我的团队列表一次查询，避免 N+1）。"""
        if not team_ids:
            return {}
        stmt = self.active_team_roles(user_id).where(UserRole.object_id.in_(team_ids))
        result: dict[uuid.UUID, set[str]] = {tid: set() for tid in team_ids}
        for team_id, code in (await self.db.execute(stmt)).all():
            if team_id in result:
                result[team_id].add(code)
        return result

    async def has_team_manager_role(self, user_id: uuid.UUID) -> bool:
        """用户是否持有任意团队的创建者 / 管理员授权（team_creator / team_admin）。"""
        stmt = (
            select(func.count())
            .select_from(UserRole)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.user_id == user_id,
                UserRole.scope == UserRoleScope.TEAM,
                Role.code.in_([RoleCode.TEAM_CREATOR, RoleCode.TEAM_ADMIN]),
            )
        )
        return int(await self.db.scalar(stmt) or 0) > 0

    async def get_team_admin_ids(self, team_id: uuid.UUID) -> set[uuid.UUID]:
        """团队的管理员授权用户 id 集合（不含创建者，创建者由 team.creator_id 标识）。"""
        stmt = (
            select(UserRole.user_id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.scope == UserRoleScope.TEAM,
                UserRole.object_id == team_id,
                Role.code == RoleCode.TEAM_ADMIN,
            )
        )
        return set((await self.db.execute(stmt)).scalars().all())

    async def _grant_scoped_role(
        self, user_id: uuid.UUID, scope: UserRoleScope, object_id: uuid.UUID, code: str
    ) -> None:
        """授予作用域角色（幂等：已存在则跳过，唯一约束兜底）。"""
        role = await self.get_by_code(code)
        if role is None:
            return
        exists = (
            await self.db.execute(
                select(UserRole.id).where(
                    UserRole.user_id == user_id,
                    UserRole.role_id == role.id,
                    UserRole.scope == scope,
                    UserRole.object_id == object_id,
                )
            )
        ).scalar_one_or_none()
        if exists is not None:
            return
        self.db.add(UserRole(user_id=user_id, role_id=role.id, scope=scope, object_id=object_id))
        await self.db.flush()

    async def _revoke_scoped_roles(
        self, user_id: uuid.UUID, scope: UserRoleScope, object_id: uuid.UUID, codes: set[str]
    ) -> None:
        """撤销用户在指定作用域对象上的角色（按角色 code 集合）。"""
        if not codes:
            return
        role_ids = (
            await self.db.execute(select(Role.id).where(Role.code.in_(codes)))
        ).scalars().all()
        if not role_ids:
            return
        await self.db.execute(
            delete(UserRole).where(
                UserRole.user_id == user_id,
                UserRole.scope == scope,
                UserRole.object_id == object_id,
                UserRole.role_id.in_(role_ids),
            )
        )
        await self.db.flush()

    async def grant_team_role(self, user_id: uuid.UUID, team_id: uuid.UUID, code: str) -> None:
        """授予团队角色（幂等：已存在则跳过，唯一约束兜底）。"""
        await self._grant_scoped_role(user_id, UserRoleScope.TEAM, team_id, code)

    async def revoke_team_roles(
        self, user_id: uuid.UUID, team_id: uuid.UUID, codes: set[str]
    ) -> None:
        """撤销用户在指定团队的角色（按角色 code 集合）。"""
        await self._revoke_scoped_roles(user_id, UserRoleScope.TEAM, team_id, codes)

    async def revoke_all_team_roles(self, team_id: uuid.UUID) -> None:
        """撤销团队全部角色授权（解散时调用）。"""
        await self.db.execute(
            delete(UserRole).where(
                UserRole.scope == UserRoleScope.TEAM,
                UserRole.object_id == team_id,
            )
        )
        await self.db.flush()

    # ---- 组织作用域授权（scope='org'、object_id=org_id，docs/contracts.md §5） ----

    async def get_org_role_codes(self, user_id: uuid.UUID, org_id: uuid.UUID) -> list[str]:
        """读取用户在指定组织的角色 code 列表。"""
        stmt = (
            select(Role.code)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(
                UserRole.user_id == user_id,
                UserRole.scope == UserRoleScope.ORG,
                UserRole.object_id == org_id,
            )
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def get_org_roles_for_orgs(
        self, user_id: uuid.UUID, org_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, set[str]]:
        """批量读取用户在多个组织的角色（我的组织列表一次查询，避免 N+1）。"""
        if not org_ids:
            return {}
        stmt = (
            select(UserRole.object_id, Role.code)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.user_id == user_id,
                UserRole.scope == UserRoleScope.ORG,
                UserRole.object_id.in_(org_ids),
            )
        )
        result: dict[uuid.UUID, set[str]] = {oid: set() for oid in org_ids}
        for org_id, code in (await self.db.execute(stmt)).all():
            if org_id in result:
                result[org_id].add(code)
        return result

    async def get_org_admin_ids(self, org_id: uuid.UUID) -> set[uuid.UUID]:
        """组织管理员授权用户 id 集合。"""
        stmt = (
            select(UserRole.user_id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.scope == UserRoleScope.ORG,
                UserRole.object_id == org_id,
                Role.code == RoleCode.ORG_ADMIN,
            )
        )
        return set((await self.db.execute(stmt)).scalars().all())

    async def org_ids_with_roles(self, user_id: uuid.UUID, codes: set[str]) -> list[uuid.UUID]:
        """用户持有任一指定组织角色的组织 id 列表（组织题库聚合查询用）。"""
        stmt = (
            select(UserRole.object_id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.user_id == user_id,
                UserRole.scope == UserRoleScope.ORG,
                Role.code.in_(codes),
                UserRole.object_id.isnot(None),
            )
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def count_org_admins(
        self, org_id: uuid.UUID, exclude_user_id: uuid.UUID | None = None
    ) -> int:
        """组织在册 org_admin 授权数（最后一名管理员保护；可排除操作对象本人）。"""
        stmt = (
            select(func.count(func.distinct(UserRole.user_id)))
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.scope == UserRoleScope.ORG,
                UserRole.object_id == org_id,
                Role.code == RoleCode.ORG_ADMIN,
            )
        )
        if exclude_user_id is not None:
            stmt = stmt.where(UserRole.user_id != exclude_user_id)
        return int(await self.db.scalar(stmt) or 0)

    async def grant_org_role(self, user_id: uuid.UUID, org_id: uuid.UUID, code: str) -> None:
        """授予组织角色（幂等：已存在则跳过，唯一约束兜底）。"""
        await self._grant_scoped_role(user_id, UserRoleScope.ORG, org_id, code)

    async def grant_org_roles(
        self, user_ids: list[uuid.UUID], org_id: uuid.UUID, code: str
    ) -> None:
        """批量授予组织角色（一次 resolve 角色行 + 单条 INSERT ... ON CONFLICT DO NOTHING）。"""
        if not user_ids:
            return
        role = await self.get_by_code(code)
        if role is None:
            return
        stmt = (
            pg_insert(UserRole)
            .values(
                [
                    {
                        "user_id": uid,
                        "role_id": role.id,
                        "scope": UserRoleScope.ORG,
                        "object_id": org_id,
                    }
                    for uid in dict.fromkeys(user_ids)
                ]
            )
            .on_conflict_do_nothing(
                index_elements=["user_id", "role_id", "scope", "object_id"],
            )
        )
        await self.db.execute(stmt)
        await self.db.flush()

    async def revoke_org_roles(
        self, user_id: uuid.UUID, org_id: uuid.UUID, codes: set[str]
    ) -> None:
        """撤销用户在指定组织的角色（按角色 code 集合）。"""
        await self._revoke_scoped_roles(user_id, UserRoleScope.ORG, org_id, codes)

    async def revoke_all_org_roles(self, org_id: uuid.UUID) -> None:
        """撤销组织全部角色授权（解散时调用）。"""
        await self.db.execute(
            delete(UserRole).where(
                UserRole.scope == UserRoleScope.ORG,
                UserRole.object_id == org_id,
            )
        )
        await self.db.flush()

    async def has_team_roles_on_teams(
        self, user_id: uuid.UUID, team_ids: list[uuid.UUID], codes: set[str]
    ) -> bool:
        """用户是否在指定团队集合中的任一团队持有指定角色（组织题目对团队管理者的只读门）。"""
        if not team_ids or not codes:
            return False
        stmt = (
            select(func.count())
            .select_from(UserRole)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                UserRole.user_id == user_id,
                UserRole.scope == UserRoleScope.TEAM,
                UserRole.object_id.in_(team_ids),
                Role.code.in_(codes),
            )
        )
        return int(await self.db.scalar(stmt) or 0) > 0
