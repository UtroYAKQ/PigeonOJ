"""用户域仓储：User / Session / Role 数据访问。"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, update, String
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.enums import UserStatus
from app.models.user import User, UserSession
from app.utils.datetime import utcnow


class UserRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return await self.db.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def create(self, email: str, password_hash: str, nickname: str) -> User:
        user = User(email=email, password=password_hash, nickname=nickname, email_verified=True)
        self.db.add(user)
        await self.db.flush()
        return user

    async def touch_last_login(self, user: User, now: datetime) -> None:
        """更新最近登录时间：直接赋值 ORM 属性（避免批量 UPDATE 使属性过期触发异步懒加载）。"""
        user.last_login_at = now

    async def get_active_by_email(self, email: str) -> User | None:
        """按邮箱精确查找 active 用户（组织成员候选查询用）。"""
        stmt = select(User).where(
            func.lower(User.email) == email, User.status == UserStatus.ACTIVE
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def list_active_ids(self, user_ids: list[uuid.UUID]) -> set[uuid.UUID]:
        """批量筛选存在且 active 的用户 id。"""
        if not user_ids:
            return set()
        rows = await self.db.execute(
            select(User.id).where(
                User.id.in_(user_ids), User.status == UserStatus.ACTIVE
            )
        )
        return set(rows.scalars().all())

    async def list_page(
        self,
        page: int,
        page_size: int,
        keyword: str | None = None,
        status: str | None = None,
    ) -> tuple[list[User], int]:
        """管理端用户列表：关键字（昵称 / 邮箱）+ 状态过滤，按注册时间倒序分页。"""
        conditions = []
        if keyword:
            kw = f"%{keyword}%"
            conditions.append(User.email.ilike(kw) | User.nickname.ilike(kw))
        if status:
            conditions.append(User.status == status)
        count_stmt = select(func.count()).select_from(User)
        stmt = select(User)
        if conditions:
            count_stmt = count_stmt.where(*conditions)
            stmt = stmt.where(*conditions)
        total = (await self.db.execute(count_stmt)).scalar_one()
        stmt = stmt.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        items = list((await self.db.execute(stmt)).scalars().all())
        return items, int(total)

    async def get_nicknames(self, user_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
        """批量读取昵称（管理列表展示用；缺失用户不出现在结果中）。"""
        if not user_ids:
            return {}
        stmt = select(User.id, User.nickname).where(User.id.in_(user_ids))
        return {uid: nickname for uid, nickname in (await self.db.execute(stmt)).all()}

    async def get_briefs(self, user_ids: list[uuid.UUID]) -> list[User]:
        """批量读取用户行（社区作者信息展示用：id / 昵称 / 头像）。"""
        if not user_ids:
            return []
        stmt = select(User).where(User.id.in_(user_ids))
        return list((await self.db.execute(stmt)).scalars().all())


class SessionRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(
        self,
        user_id: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
        device_info: str | None,
        ip_address: str | None,
        user_agent: str | None,
        location: str | None = None,
    ) -> UserSession:
        session = UserSession(
            user_id=user_id,
            token=token_hash,
            expires_at=expires_at,
            device_info=device_info,
            ip_address=ip_address,
            user_agent=user_agent,
            location=location,
            last_active_at=utcnow(),
        )
        self.db.add(session)
        await self.db.flush()
        return session

    async def get_valid_by_token(self, token_hash: str, now: datetime) -> UserSession | None:
        stmt = select(UserSession).where(
            UserSession.token == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def get_by_id(self, session_id: uuid.UUID) -> UserSession | None:
        return await self.db.get(UserSession, session_id)

    async def touch_activity(self, token_hash: str, now: datetime) -> None:
        """按 token 回写会话活跃时间（认证链路节流调用；无需先查行，条件 UPDATE 即可）。"""
        await self.db.execute(
            update(UserSession)
            .where(UserSession.token == token_hash, UserSession.revoked_at.is_(None))
            .values(last_active_at=now)
            .execution_options(synchronize_session=False)
        )

    async def list_active_by_user(self, user_id: uuid.UUID) -> list[UserSession]:
        stmt = (
            select(UserSession)
            .where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > utcnow(),
            )
            .order_by(UserSession.created_at.desc())
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def list_online_sessions(
        self, window_seconds: int, page: int, page_size: int, keyword: str | None = None
    ) -> tuple[list[tuple[UserSession, User]], int]:
        """在线用户（管理端）：每用户每设备最近活跃会话（last_active_at 在窗口内且会话有效）。

        同 (user_id, device_info) 只保留最近活跃一行——登录侧同设备去重存在并发窗口
        （并发登录事务互不可见，见 services/user.py login），可能残留同设备双会话；
        展示层在此收敛，保证「每行 = 一台在线设备」（admin.md 在线用户面板）。
        device_info 为 NULL（UA 无法识别）不参与去重，与登录侧语义一致：各自成行。
        返回 (会话, 用户) 行按活跃时间倒序分页；total 为去重后的在线设备数。
        keyword 非空时按昵称 / 邮箱模糊过滤。
        """
        deadline = utcnow() - timedelta(seconds=window_seconds)
        conditions = [
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > utcnow(),
            UserSession.last_active_at > deadline,
        ]
        if keyword:
            kw = f"%{keyword}%"
            conditions.append(or_(User.nickname.ilike(kw), User.email.ilike(kw)))
        # NULL 设备标识须以会话 id 充当分组键：PostgreSQL 窗口分区把 NULL 视为同组，
        # 直接按 device_info 分区会把所有「未知设备」会话错误合并成一行
        device_key = func.coalesce(UserSession.device_info, func.cast(UserSession.id, String))
        ranked = (
            select(
                UserSession,
                User,
                func.row_number()
                .over(
                    partition_by=(UserSession.user_id, device_key),
                    order_by=(UserSession.last_active_at.desc(), UserSession.created_at.desc()),
                )
                .label("rn"),
            )
            .join(User, User.id == UserSession.user_id)
            .where(*conditions)
            .subquery()
        )
        session_row = aliased(UserSession, ranked)
        user_row = aliased(User, ranked)
        deduped = select(session_row, user_row).where(ranked.c.rn == 1)
        total = (
            await self.db.execute(select(func.count()).select_from(deduped.subquery()))
        ).scalar_one()
        stmt = (
            deduped.order_by(ranked.c.last_active_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list((await self.db.execute(stmt)).all()), total

    async def list_valid_by_device(
        self, user_id: uuid.UUID, device_info: str, exclude_token: str | None = None
    ) -> list[UserSession]:
        """同用户同设备标识的有效会话（同设备去重：登录替换旧会话用）。"""
        stmt = select(UserSession).where(
            UserSession.user_id == user_id,
            UserSession.device_info == device_info,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > utcnow(),
        )
        if exclude_token:
            stmt = stmt.where(UserSession.token != exclude_token)
        return list((await self.db.execute(stmt)).scalars().all())

    async def delete_others_by_user(self, user_id: uuid.UUID, keep_token: str) -> int:
        """物理删除该用户除 keep_token 外的全部会话行（一键下线其他设备，与登出同语义），返回删除数。"""
        result = await self.db.execute(
            delete(UserSession)
            .where(UserSession.user_id == user_id, UserSession.token != keep_token)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount or 0

    async def revoke(self, session: UserSession, now: datetime) -> None:
        session.revoked_at = now
        await self.db.flush()

    async def delete(self, session: UserSession) -> None:
        """物理删除会话记录（退出登录时调用，不留存记录）。"""
        await self.db.delete(session)
        await self.db.flush()

    async def revoke_all_by_user(self, user_id: uuid.UUID, now: datetime) -> None:
        await self.db.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
            .execution_options(synchronize_session=False)
        )
