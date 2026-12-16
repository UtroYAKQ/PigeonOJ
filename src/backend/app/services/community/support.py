"""社区支撑：频控窗口 / 摘要常量、冷却槽与视图装配。"""
from __future__ import annotations

import uuid

from app.core.exceptions import APIError, RATE_LIMITED
from app.core.redis import get_redis
from app.models.community import PlazaPost, Comment, Solution
from app.schemas.community import AuthorBrief, CommentOut, CommentReplyTo, SolutionSummary

SOLUTION_CREATE_COOLDOWN_SECONDS = 60
COMMENT_CREATE_COOLDOWN_SECONDS = 3
REPORT_CREATE_COOLDOWN_SECONDS = 60
PLAZA_POST_CREATE_COOLDOWN_SECONDS = 60
EXCERPT_MAX_CHARS = 200
COMMENT_REPLY_PREVIEW_LIMIT = 2
FEATURE_SWITCHES_KEY = "community.feature_switches"
COOLDOWN_KEY_PREFIX = "community:cooldown:"
_UNKNOWN_AUTHOR_NICKNAME = "未知用户"


async def _claim_cooldown(
    kind: str, user_id: uuid.UUID, window_seconds: int, scope: str = ""
) -> None:
    """认领冷却槽（SETNX + TTL）；冷却中抛 4002（窗口内重复请求不重置 TTL）。

    scope 用于把冷却隔离到具体目标（如同一题解 / 同一父评论），避免跨场景误伤。
    """
    key = f"{COOLDOWN_KEY_PREFIX}{kind}:{user_id}{scope}"
    claimed = await get_redis().set(key, "1", nx=True, ex=max(1, window_seconds))
    if not claimed:
        raise APIError(RATE_LIMITED, "操作过于频繁，请稍后再试", 429)


def _solution_summary(
    row: Solution, author: AuthorBrief, comment_count: int
) -> SolutionSummary:
    return SolutionSummary(
        id=row.id,
        problem_id=row.problem_id,
        author=author,
        title=row.title,
        excerpt=row.content[:EXCERPT_MAX_CHARS],
        status=row.status,
        comment_count=comment_count,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _comment_out(
    row: Comment,
    authors: dict[uuid.UUID, AuthorBrief],
    reply_targets: dict[uuid.UUID, Comment] | None = None,
) -> CommentOut:
    """软删行输出占位：content / author 置空（community.md「数据所有权」）。"""
    if row.is_deleted:
        return CommentOut(
            id=row.id,
            parent_id=row.parent_id,
            content=None,
            author=None,
            is_deleted=True,
            created_at=row.created_at,
        )
    reply_to = None
    if row.reply_to_id is not None:
        target = (reply_targets or {}).get(row.reply_to_id)
        if target is None or target.is_deleted:
            reply_to = CommentReplyTo(id=row.reply_to_id, author=None, is_deleted=True)
        else:
            reply_to = CommentReplyTo(
                id=target.id,
                author=authors.get(
                    target.user_id,
                    AuthorBrief(id=target.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME, avatar_url=None),
                ),
            )
    return CommentOut(
        id=row.id,
        parent_id=row.parent_id,
        reply_to=reply_to,
        content=row.content,
        author=authors.get(
            row.user_id,
            AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME, avatar_url=None),
        ),
        is_deleted=False,
        created_at=row.created_at,
    )


def _plaza_post_excerpt(row: PlazaPost) -> str:
    """列表摘要：仅取 Markdown 说明（广场已无代码字段语义）。"""
    if row.description:
        return row.description[:EXCERPT_MAX_CHARS]
    return ""