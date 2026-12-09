from __future__ import annotations
import uuid
from app.core.exceptions import (
    APIError,
    AUTH_NOT_LOGGED_IN,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.access import AccessRequest, Action, PlazaPostPolicy, PolicySet, require
from app.enums import PlazaPostStatus
from app.models.community import PlazaPost
from app.models.user import User
from app.schemas.community import (
    AuthorBrief,
    PlazaPostCreate,
    PlazaPostDetail,
    PlazaPostSummary,
    PlazaPostUpdate,
)
from app.utils.datetime import utcnow
from app.services.community.support import (
    PLAZA_POST_CREATE_COOLDOWN_SECONDS,
    _UNKNOWN_AUTHOR_NICKNAME,
    _claim_cooldown,
    _plaza_post_excerpt,
)


class PlazaPostCases:
    async def _require_plaza_post(self, share_id: uuid.UUID) -> PlazaPost:
        row = await self.plaza_posts.get_by_id(share_id)
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "广场内容不存在", 404)
        return row

    async def _require_plaza_post_readable(self, row: PlazaPost, user: User | None) -> None:
        """published 对所有人可见；removed 仅作者与 admin（404 不泄漏存在性）。"""
        if row.status == PlazaPostStatus.PUBLISHED:
            return
        await require(
            PolicySet(PlazaPostPolicy()),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=row,
                action=Action.VIEW,
            ),
        )

    async def _plaza_post_detail_out(self, row: PlazaPost, author: AuthorBrief) -> PlazaPostDetail:
        return PlazaPostDetail(
            id=row.id,
            author=author,
            title=row.title,
            description_excerpt=_plaza_post_excerpt(row),
            status=row.status,
            created_at=row.created_at,
            updated_at=row.updated_at,
            description=row.description,
        )

    async def list_plaza_posts(
        self,
        user: User | None,
        page: int,
        page_size: int,
        keyword: str | None,
        mine: bool,
    ) -> tuple[list[PlazaPostSummary], int]:
        author_id = None
        if mine:
            if user is None:
                raise APIError(AUTH_NOT_LOGGED_IN, "查看我的分享需要登录", 401)
            author_id = user.id
        rows, total = await self.plaza_posts.list_public(
            page, page_size, keyword, author_id
        )
        authors = await self._author_briefs([r.user_id for r in rows])
        items = [
            PlazaPostSummary(
                id=row.id,
                author=authors.get(
                    row.user_id, AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME)
                ),
                title=row.title,
                description_excerpt=_plaza_post_excerpt(row),
                status=row.status,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ]
        return items, total

    async def list_author_plaza_posts(
        self, author_id: uuid.UUID, page: int, page_size: int
    ) -> tuple[list[PlazaPostSummary], int]:
        """对外主页：某作者已发布的广场内容（removed 不展示）。"""
        await self._require_visible_author(author_id)
        rows, total = await self.plaza_posts.list_by_author(author_id, page, page_size)
        authors = await self._author_briefs([r.user_id for r in rows])
        items = [
            PlazaPostSummary(
                id=row.id,
                author=authors.get(
                    row.user_id,
                    AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME),
                ),
                title=row.title,
                description_excerpt=_plaza_post_excerpt(row),
                status=row.status,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ]
        return items, total

    async def get_plaza_post(self, share_id: uuid.UUID, user: User | None) -> PlazaPostDetail:
        row = await self._require_plaza_post(share_id)
        await self._require_plaza_post_readable(row, user)
        authors = await self._author_briefs([row.user_id])
        return await self._plaza_post_detail_out(
            row,
            author=authors.get(
                row.user_id, AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME)
            ),
        )

    async def create_plaza_post(self, user: User, body: PlazaPostCreate) -> PlazaPostDetail:
        await self._require_plaza_enabled()
        await _claim_cooldown("plaza", user.id, PLAZA_POST_CREATE_COOLDOWN_SECONDS)
        row = await self.plaza_posts.create(
            PlazaPost(
                user_id=user.id,
                title=body.title,
                description=body.description,
            )
        )
        return await self._plaza_post_detail_out(row, AuthorBrief.model_validate(user))

    async def update_plaza_post(
        self, share_id: uuid.UUID, user: User, body: PlazaPostUpdate
    ) -> PlazaPostDetail:
        """owner 编辑；admin 不经此端点改内容（治理走 admin status 端点）。"""
        await self._require_plaza_enabled()
        row = await self._require_plaza_post(share_id)
        await require(
            PolicySet(PlazaPostPolicy()),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=row,
                action=Action.MANAGE,
            ),
        )
        if row.status == PlazaPostStatus.REMOVED:
            raise APIError(RESOURCE_STATE_CONFLICT, "分享已下架，不可编辑", 409)
        if body.title is not None:
            row.title = body.title

        if body.description is not None:
            row.description = body.description or None
        row.updated_at = utcnow()
        await self.db.flush()
        return await self._plaza_post_detail_out(row, AuthorBrief.model_validate(user))

    async def remove_plaza_post(self, share_id: uuid.UUID, user: User) -> None:
        """下架（owner / admin；幂等；恢复仅经 admin 端点）。"""
        await self._require_plaza_enabled()
        row = await self._require_plaza_post(share_id)
        await require(
            PolicySet(PlazaPostPolicy()),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=row,
                action=Action.MODERATE,
            ),
        )
        if row.status != PlazaPostStatus.REMOVED:
            row.status = PlazaPostStatus.REMOVED
            row.updated_at = utcnow()
            await self.db.flush()
