"""社区服务：官方题解展示、用户题解分享、评论与举报（docs/contracts.md §11）。

门控复用：题目可见性一律经 ProblemService.get_detail（题解 / 评论继承题目可见性），

功能开关读 system_configs `community.feature_switches`（admin.md community 域）。
频控：Redis 固定窗口（SETNX + TTL，docs/architecture.md §5 频控口径）。
"""
from __future__ import annotations
import uuid
from app.core.exceptions import (
    APIError,
    RATE_LIMITED,
)
from app.core.redis import get_redis
from app.models.community import CodeShare, Comment, Solution
from app.schemas.community import (
    AuthorBrief,
    CommentOut,
    SolutionSummary,
)
SOLUTION_CREATE_COOLDOWN_SECONDS = 60
COMMENT_CREATE_COOLDOWN_SECONDS = 3
REPORT_CREATE_COOLDOWN_SECONDS = 60
CODE_SHARE_CREATE_COOLDOWN_SECONDS = 60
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
def _comment_out(row: Comment, authors: dict[uuid.UUID, AuthorBrief]) -> CommentOut:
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
    return CommentOut(
        id=row.id,
        parent_id=row.parent_id,
        content=row.content,
        author=authors.get(
            row.user_id,
            AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME, avatar_url=None),
        ),
        is_deleted=False,
        created_at=row.created_at,
    )
def _code_share_excerpt(row: CodeShare) -> str:
    """列表摘要：说明优先，无说明退化为代码首行（截断）。"""
    if row.description:
        return row.description[:EXCERPT_MAX_CHARS]
    stripped = row.code.strip()
    return stripped.splitlines()[0][:120] if stripped else ""
