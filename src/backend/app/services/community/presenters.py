"""社区视图装配：题解摘要、评论输出占位、代码分享摘要。"""
from __future__ import annotations

import uuid

from app.models.community import CodeShare, Comment, Solution
from app.schemas.community import AuthorBrief, CommentOut, SolutionSummary
from app.services.community.constants import (
    EXCERPT_MAX_CHARS,
    _UNKNOWN_AUTHOR_NICKNAME,
)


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