"""用户会话仓储：登录会话读取与活跃回写。"""
from __future__ import annotations
import uuid
from datetime import datetime, timedelta
from sqlalchemy import delete, func, or_, select, update, String
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from app.enums import UserStatus
from app.models.user import User, UserSession
from app.utils.datetime import utcnow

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
            .where(
                UserSession.token == token_hash, UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
                or_(UserSession.last_active_at.is_(None), UserSession.last_active_at < now),
            )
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
        now = utcnow()
        deadline = now - timedelta(seconds=window_seconds)
        conditions = [
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            UserSession.last_active_at >= deadline,
            or_(
                User.status == UserStatus.ACTIVE,
                (User.status == UserStatus.FROZEN) & (User.frozen_until <= now),
            ),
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
