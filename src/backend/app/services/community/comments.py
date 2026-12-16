from __future__ import annotations
import uuid
from app.core.exceptions import (
    APIError,
    PARAM_FORMAT_INVALID,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.access import (
    AccessRequest,
    Action,
    CommentPolicy,
    PolicySet,
    require,
    require_site_admin,
)
from app.enums import (
    CommentTargetType,
)
from app.models.community import PlazaPost, Comment, Solution
from app.models.user import User
from app.schemas.community import (
    AuthorBrief,
    CommentCreate,
    CommentOut,
)
from app.utils.datetime import utcnow
from app.services.community.support import (
    COMMENT_CREATE_COOLDOWN_SECONDS,
    COMMENT_REPLY_PREVIEW_LIMIT,
    _claim_cooldown,
    _comment_out,
)


class CommentCases:
    async def _require_comment_target(
        self, target_type: str, target_id: uuid.UUID, user: User | None
    ) -> Solution | PlazaPost:
        """评论目标可见性门控：题解继承题目可见性；广场内容 published 公开 /
        removed 仅作者与 admin（removed 可读但不可评，见 create_comment）。"""
        if target_type == CommentTargetType.SOLUTION:
            row: Solution | PlazaPost = await self.solutions.get_by_id(target_id)
            if row is None:
                raise APIError(RESOURCE_NOT_FOUND, "评论目标不存在", 404)
            await self._require_problem_readable(row.problem_id, user)
            await self._require_solution_readable(row, user)  # type: ignore[arg-type]
            return row
        if target_type == CommentTargetType.PLAZA_POST:
            share = await self.plaza_posts.get_by_id(target_id)
            if share is None:
                raise APIError(RESOURCE_NOT_FOUND, "评论目标不存在", 404)
            await self._require_plaza_post_readable(share, user)
            return share
        raise APIError(PARAM_FORMAT_INVALID, "暂不支持该评论目标", 400)

    async def visible_target(self, comment: Comment, user: User) -> Solution | PlazaPost:
        return await self._require_comment_target(comment.target_type, comment.target_id, user)

    async def list_comments(
        self,
        target_type: str,
        target_id: uuid.UUID,
        user: User | None,
        page: int,
        page_size: int,
        parent_id: uuid.UUID | None,
        include_deleted: bool,
    ) -> tuple[list[CommentOut], int]:
        if include_deleted:
            await require_site_admin(await self._actor_for(user))
        await self._require_comment_target(target_type, target_id, user)
        if parent_id is not None:
            parent = await self.comments.get_by_id(parent_id)
            if (
                parent is None
                or parent.target_type != target_type
                or parent.target_id != target_id
                or parent.parent_id is not None
            ):
                raise APIError(RESOURCE_NOT_FOUND, "评论不存在", 404)
            rows, total = await self.comments.list_replies(
                parent_id, page, page_size, include_deleted
            )
            authors = await self._author_briefs([r.user_id for r in rows])
            items = [_comment_out(row, authors) for row in rows]
            return items, total
        rows, total = await self.comments.list_top(
            target_type, target_id, page, page_size, include_deleted
        )
        reply_counts = await self.comments.count_replies([r.id for r in rows])
        grouped = await self.comments.replies_for_parents([r.id for r in rows], include_deleted)
        authors = await self._author_briefs(
            [r.user_id for r in rows]
            + [c.user_id for group in grouped.values() for c in group]
        )
        items: list[CommentOut] = []
        for row in rows:
            out = _comment_out(row, authors)
            out.reply_count = reply_counts.get(row.id, 0)
            out.replies = [
                _comment_out(reply, authors)
                for reply in grouped.get(row.id, [])[:COMMENT_REPLY_PREVIEW_LIMIT]
            ]
            items.append(out)
        return items, total

    async def create_comment(self, user: User, body: CommentCreate) -> CommentOut:
        await self._require_comments_enabled()
        target = await self._require_comment_target(body.target_type, body.target_id, user)
        if target.status != "published":
            raise APIError(RESOURCE_STATE_CONFLICT, "评论目标当前不可评论", 409)
        if body.parent_id is not None:
            parent = await self.comments.get_by_id(body.parent_id)
            if (
                parent is None
                or parent.target_type != body.target_type
                or parent.target_id != body.target_id
                or parent.parent_id is not None
            ):
                raise APIError(RESOURCE_STATE_CONFLICT, "回复的评论不存在", 409)
            if parent.is_deleted:
                raise APIError(RESOURCE_STATE_CONFLICT, "回复的评论已删除", 409)
        await _claim_cooldown(
            "comment",
            user.id,
            COMMENT_CREATE_COOLDOWN_SECONDS,
            f":{body.target_type}:{body.target_id}:{body.parent_id or 'top'}",
        )
        comment = await self.comments.create(
            Comment(
                user_id=user.id,
                target_type=body.target_type,
                target_id=body.target_id,
                parent_id=body.parent_id,
                content=body.content,
            )
        )
        recipients: dict[uuid.UUID, list[str]] = {}
        if body.parent_id:
            recipients[parent.user_id] = ["comment_reply"]
        category = "solution_comment" if body.target_type == "solution" else "plaza_comment"
        recipients.setdefault(target.user_id, []).append(category)
        recipients.pop(user.id, None)
        for uid, kinds in recipients.items():
            settings = await self.inbox.settings(uid)
            for kind in kinds:
                if settings is None or getattr(settings, kind):
                    await self.inbox.notify(uid, comment.id, kind)
                    break
        return _comment_out(comment, {user.id: AuthorBrief.model_validate(user)})

    async def delete_comment(self, comment_id: uuid.UUID, user: User) -> None:
        """软删（owner / admin；幂等；恢复走 admin 端点）。"""
        row = await self.comments.get_by_id(comment_id)
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "评论不存在", 404)
        await self._require_comment_target(row.target_type, row.target_id, user)
        await require(
            PolicySet(CommentPolicy()),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=row,
                action=Action.MODERATE,
            ),
        )
        if not row.is_deleted:
            row.is_deleted = True
            row.updated_at = utcnow()
            await self.db.flush()
