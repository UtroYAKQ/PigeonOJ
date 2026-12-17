"""用户社交：关注 / 取关 / 关注列表 / 粉丝列表 / 用户搜索。

关注是纯关系信号（docs/contracts.md §4.2）：
- 不参与任何权限判定，不产生通知或动态流；
- 关注 / 粉丝列表与计数只展示 active / frozen 账号，banned / deleted 不出现但关系保留；
- 写操作幂等；自关注 1001，目标不可见 3001，关注数上限 3002，频控 4002。
"""
from __future__ import annotations

import uuid

from app.core.exceptions import (
    APIError,
    PARAM_FORMAT_INVALID,
    RATE_LIMITED,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.core.redis import SOCIAL_RATE_KEY_PREFIX, redis_incr
from app.models.user import User, UserFollow
from app.repositories.follow import VISIBLE_USER_STATUSES
from app.schemas.user import FollowStateOut, UserPublicProfileOut, UserSocialItemOut
from app.services.user.constants import (
    MAX_FOLLOWING,
    SOCIAL_FOLLOW_RATE_MAX,
    SOCIAL_RATE_WINDOW_SECONDS,
    SOCIAL_SEARCH_LIMIT,
    SOCIAL_SEARCH_RATE_MAX,
    logger,
)


class UserSocialCases:
    # ---- 写操作 ----

    async def follow(self, viewer: User, target_id: uuid.UUID) -> FollowStateOut:
        if target_id == viewer.id:
            raise APIError(PARAM_FORMAT_INVALID, "不能关注自己", 400)
        await self._enforce_social_rate("follow", viewer.id, SOCIAL_FOLLOW_RATE_MAX)
        target = await self._get_visible_user(target_id)
        if not await self.follows.is_following(viewer.id, target.id):
            following_count = await self.follows.count_following(viewer.id)
            if following_count >= MAX_FOLLOWING:
                raise APIError(RESOURCE_STATE_CONFLICT, "关注数已达上限（1000）", 409)
            await self.follows.add(viewer.id, target.id)
            await self.db.flush()
            logger.info("user %s followed user %s", viewer.id, target.id)
        return await self._follow_state(viewer, target)

    async def unfollow(self, viewer: User, target_id: uuid.UUID) -> FollowStateOut:
        if target_id == viewer.id:
            raise APIError(PARAM_FORMAT_INVALID, "不能取消关注自己", 400)
        await self._enforce_social_rate("follow", viewer.id, SOCIAL_FOLLOW_RATE_MAX)
        target = await self.users.get_by_id(target_id)
        if target is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        removed = await self.follows.remove(viewer.id, target.id)
        if removed:
            await self.db.flush()
            logger.info("user %s unfollowed user %s", viewer.id, target.id)
        return await self._follow_state(viewer, target)

    # ---- 列表 ----

    async def list_following(
        self,
        target_id: uuid.UUID,
        viewer: User | None,
        *,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[UserSocialItemOut], int]:
        target = await self._get_visible_user(target_id)
        rows, total = await self.follows.list_following(
            target.id, page=page, page_size=page_size, keyword=keyword
        )
        return await self._to_items(rows, viewer), total

    async def list_followers(
        self,
        target_id: uuid.UUID,
        viewer: User | None,
        *,
        page: int,
        page_size: int,
        keyword: str | None = None,
    ) -> tuple[list[UserSocialItemOut], int]:
        target = await self._get_visible_user(target_id)
        rows, total = await self.follows.list_followers(
            target.id, page=page, page_size=page_size, keyword=keyword
        )
        return await self._to_items(rows, viewer), total

    async def get_public_profile(
        self, target_id: uuid.UUID, viewer: User | None
    ) -> UserPublicProfileOut:
        """对外个人主页资料：仅公开社交字段 + 关注计数 + viewer 关系状态。

        匿名 viewer 的关系全部为 False；目标不可见（banned / deleted / 不存在）→ 404。
        """
        target = await self._get_visible_user(target_id)
        viewer_id = viewer.id if viewer is not None else None
        relations = await self.follows.relations_with(viewer_id, [target.id])
        is_following, is_followed_by = relations.get(target.id, (False, False))
        return UserPublicProfileOut(
            id=target.id,
            nickname=target.nickname,
            avatar_url=target.avatar_url,
            signature=target.signature,
            affiliation=target.affiliation,
            created_at=target.created_at,
            followers_count=await self.follows.count_followers(target.id),
            following_count=await self.follows.count_following(target.id),
            is_following=is_following,
            is_followed_by=is_followed_by,
            is_self=viewer_id is not None and viewer_id == target.id,
        )

    async def search_users(
        self, viewer: User, keyword: str, *, limit: int = SOCIAL_SEARCH_LIMIT
    ) -> list[UserSocialItemOut]:
        await self._enforce_social_rate("search", viewer.id, SOCIAL_SEARCH_RATE_MAX)
        needle = keyword.strip()
        if not needle:
            return []
        users = await self.follows.search_users(
            needle,
            exclude_user_id=viewer.id,
            limit=min(max(limit, 1), SOCIAL_SEARCH_LIMIT),
        )
        return await self._to_search_items(users, viewer)

    # ---- 内部工具 ----

    async def _get_visible_user(self, user_id: uuid.UUID) -> User:
        user = await self.users.get_by_id(user_id)
        if user is None or user.status not in VISIBLE_USER_STATUSES:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        return user

    async def _follow_state(self, viewer: User, target: User) -> FollowStateOut:
        return FollowStateOut(
            is_following=await self.follows.is_following(viewer.id, target.id),
            is_followed_by=await self.follows.is_following(target.id, viewer.id),
            followers_count=await self.follows.count_followers(target.id),
            following_count=await self.follows.count_following(target.id),
        )

    async def _to_items(
        self, rows: list[tuple[UserFollow, User]], viewer: User | None
    ) -> list[UserSocialItemOut]:
        relations = await self.follows.relations_with(
            viewer.id if viewer is not None else None, [user.id for _, user in rows]
        )
        items: list[UserSocialItemOut] = []
        for follow, user in rows:
            is_following, is_followed_by = relations.get(user.id, (False, False))
            items.append(
                UserSocialItemOut(
                    id=user.id,
                    nickname=user.nickname,
                    avatar_url=user.avatar_url,
                    signature=user.signature,
                    followed_at=follow.created_at,
                    is_following=is_following,
                    is_followed_by=is_followed_by,
                    is_self=viewer is not None and viewer.id == user.id,
                )
            )
        return items

    async def _to_search_items(
        self, users: list[User], viewer: User
    ) -> list[UserSocialItemOut]:
        relations = await self.follows.relations_with(viewer.id, [user.id for user in users])
        items: list[UserSocialItemOut] = []
        for user in users:
            is_following, is_followed_by = relations.get(user.id, (False, False))
            items.append(
                UserSocialItemOut(
                    id=user.id,
                    nickname=user.nickname,
                    avatar_url=user.avatar_url,
                    signature=user.signature,
                    is_following=is_following,
                    is_followed_by=is_followed_by,
                )
            )
        return items

    @staticmethod
    async def _enforce_social_rate(kind: str, user_id: uuid.UUID, limit: int) -> None:
        """固定窗口频控；Redis 异常时降级放行（不因缓存故障阻断社交操作）。"""
        try:
            count = await redis_incr(
                f"{SOCIAL_RATE_KEY_PREFIX}{kind}:{user_id}",
                SOCIAL_RATE_WINDOW_SECONDS,
            )
        except Exception:  # noqa: BLE001 - 缓存不可用时降级
            logger.warning("社交频控读取失败，降级放行 kind=%s user=%s", kind, user_id)
            return
        if count > limit:
            raise APIError(RATE_LIMITED, "操作过于频繁，请稍后再试", 429)
