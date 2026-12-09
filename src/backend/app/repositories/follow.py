"""用户关注仓储：user_follows 数据访问（docs/contracts.md §4.2）。

关注关系只存边；列表展示与计数统一按「可见账号」（active / frozen）过滤：
banned / deleted 用户不出现在关注 / 粉丝列表，也不计入数量，但关注边保留，
账号恢复后自动重新出现。
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.enums import UserStatus
from app.models.user import User, UserFollow

VISIBLE_USER_STATUSES = (UserStatus.ACTIVE, UserStatus.FROZEN)


class UserFollowRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def is_following(self, follower_id: uuid.UUID, followee_id: uuid.UUID) -> bool:
        stmt = select(UserFollow.follower_id).where(
            UserFollow.follower_id == follower_id,
            UserFollow.followee_id == followee_id,
        )
        return (await self.db.execute(stmt)).scalar_one_or_none() is not None

    async def add(self, follower_id: uuid.UUID, followee_id: uuid.UUID) -> bool:
        """新增关注边；已存在时 DO NOTHING（幂等）。返回是否真正插入。"""
        stmt = (
            pg_insert(UserFollow)
            .values(follower_id=follower_id, followee_id=followee_id)
            .on_conflict_do_nothing()
            .returning(UserFollow.follower_id)
        )
        return (await self.db.execute(stmt)).scalar_one_or_none() is not None

    async def remove(self, follower_id: uuid.UUID, followee_id: uuid.UUID) -> bool:
        """删除关注边；不存在时返回 False（调用方按幂等处理）。"""
        stmt = select(UserFollow).where(
            UserFollow.follower_id == follower_id,
            UserFollow.followee_id == followee_id,
        )
        row = (await self.db.execute(stmt)).scalar_one_or_none()
        if row is None:
            return False
        await self.db.delete(row)
        return True

    async def count_following(self, user_id: uuid.UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(UserFollow)
            .join(User, User.id == UserFollow.followee_id)
            .where(
                UserFollow.follower_id == user_id,
                User.status.in_(VISIBLE_USER_STATUSES),
            )
        )
        return int((await self.db.execute(stmt)).scalar() or 0)

    async def count_followers(self, user_id: uuid.UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(UserFollow)
            .join(User, User.id == UserFollow.follower_id)
            .where(
                UserFollow.followee_id == user_id,
                User.status.in_(VISIBLE_USER_STATUSES),
            )
        )
        return int((await self.db.execute(stmt)).scalar() or 0)

    async def list_following(
        self,
        user_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[tuple[UserFollow, User]], int]:
        """某人关注的人（按关注时间倒序）。返回 (关注边, 被关注用户) 行。"""
        conditions = [
            UserFollow.follower_id == user_id,
            User.status.in_(VISIBLE_USER_STATUSES),
        ]
        if keyword:
            conditions.append(User.nickname.ilike(f"%{keyword}%"))
        count_stmt = (
            select(func.count())
            .select_from(UserFollow)
            .join(User, User.id == UserFollow.followee_id)
            .where(*conditions)
        )
        total = int((await self.db.execute(count_stmt)).scalar() or 0)
        stmt = (
            select(UserFollow, User)
            .join(User, User.id == UserFollow.followee_id)
            .where(*conditions)
            .order_by(UserFollow.created_at.desc(), UserFollow.followee_id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = list((await self.db.execute(stmt)).all())
        return [(row[0], row[1]) for row in rows], total

    async def list_followers(
        self,
        user_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[tuple[UserFollow, User]], int]:
        """某人的粉丝（按关注时间倒序）。返回 (关注边, 粉丝用户) 行。"""
        conditions = [
            UserFollow.followee_id == user_id,
            User.status.in_(VISIBLE_USER_STATUSES),
        ]
        if keyword:
            conditions.append(User.nickname.ilike(f"%{keyword}%"))
        count_stmt = (
            select(func.count())
            .select_from(UserFollow)
            .join(User, User.id == UserFollow.follower_id)
            .where(*conditions)
        )
        total = int((await self.db.execute(count_stmt)).scalar() or 0)
        stmt = (
            select(UserFollow, User)
            .join(User, User.id == UserFollow.follower_id)
            .where(*conditions)
            .order_by(UserFollow.created_at.desc(), UserFollow.follower_id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = list((await self.db.execute(stmt)).all())
        return [(row[0], row[1]) for row in rows], total

    async def relations_with(
        self, viewer_id: uuid.UUID | None, target_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[bool, bool]]:
        """批量查询 viewer 与目标用户的双向关注状态。

        返回 target_id → (viewer 关注 target, target 关注 viewer)。
        匿名 viewer 全部为 (False, False)。
        """
        result: dict[uuid.UUID, tuple[bool, bool]] = {
            target_id: (False, False) for target_id in target_ids
        }
        if viewer_id is None or not target_ids:
            return result
        stmt = select(UserFollow.follower_id, UserFollow.followee_id).where(
            or_(
                and_(
                    UserFollow.follower_id == viewer_id,
                    UserFollow.followee_id.in_(target_ids),
                ),
                and_(
                    UserFollow.followee_id == viewer_id,
                    UserFollow.follower_id.in_(target_ids),
                ),
            )
        )
        for follower_id, followee_id in (await self.db.execute(stmt)).all():
            if follower_id == viewer_id:
                current = result.get(followee_id, (False, False))
                result[followee_id] = (True, current[1])
            elif followee_id == viewer_id:
                current = result.get(follower_id, (False, False))
                result[follower_id] = (current[0], True)
        return result

    async def search_users(
        self,
        keyword: str,
        *,
        exclude_user_id: uuid.UUID,
        limit: int,
    ) -> list[User]:
        """按昵称模糊搜索可见用户（不返回邮箱，调用方负责构造公开字段）。"""
        stmt = (
            select(User)
            .where(
                User.status.in_(VISIBLE_USER_STATUSES),
                User.id != exclude_user_id,
                User.nickname.ilike(f"%{keyword}%"),
            )
            .order_by(User.nickname, User.id)
            .limit(limit)
        )
        return list((await self.db.execute(stmt)).scalars().all())
