"""用户仓储：User 数据访问。"""
from __future__ import annotations
import uuid
from datetime import datetime
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.enums import UserStatus
from app.models.user import User

class UserRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return await self.db.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        return (await self.db.execute(stmt)).scalar_one_or_none()

    async def freeze_after_login_failures(self, user_id: uuid.UUID, until: datetime) -> bool:
        """Freeze only an active account; never overwrite a concurrent moderation change."""
        stmt = (
            update(User)
            .where(User.id == user_id, User.status == UserStatus.ACTIVE)
            .values(status=UserStatus.FROZEN, frozen_until=until)
            .returning(User.id)
            .execution_options(synchronize_session=False)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none() is not None

    async def thaw_expired_login_freeze(self, user_id: uuid.UUID, now: datetime) -> bool:
        """Restore only the currently expired timed freeze; NULL means a manual freeze."""
        stmt = (
            update(User)
            .where(
                User.id == user_id,
                User.status == UserStatus.FROZEN,
                User.frozen_until <= now,
            )
            .values(status=UserStatus.ACTIVE, frozen_until=None)
            .returning(User.id)
            .execution_options(synchronize_session=False)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none() is not None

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
