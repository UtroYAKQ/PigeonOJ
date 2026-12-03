from __future__ import annotations
import uuid
from app.core.exceptions import (
    APIError,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    SolutionStatus,
)
from app.schemas.community import (
    AdminCodeShareDetailOut,
    AdminCodeShareOut,
    AdminSolutionDetailOut,
    AdminSolutionOut,
    AuthorBrief,
    CommentAdminOut,
    ProblemBrief,
)
from app.utils.datetime import utcnow
from app.utils.pagination import PaginatedResponse
from app.services.community.common import (
    EXCERPT_MAX_CHARS,
    _UNKNOWN_AUTHOR_NICKNAME,
    _code_share_excerpt,
)


class CommunityAdminCases:
    async def admin_list_solutions(
        self,
        page: int,
        page_size: int,
        status: str | None,
        keyword: str | None,
        problem_id: uuid.UUID | None,
    ) -> PaginatedResponse[AdminSolutionOut]:
        rows, total = await self.solutions.list_admin(page, page_size, status, keyword, problem_id)
        counts = await self.solutions.count_comments([r.id for r in rows])
        authors = await self._author_briefs([r.user_id for r in rows])
        titles = await self.problem_repo.get_titles(list({r.problem_id for r in rows}))
        items = [
            AdminSolutionOut(
                id=row.id,
                problem=ProblemBrief(
                    id=row.problem_id, title=titles.get(row.problem_id, "未知题目")
                ),
                author=authors.get(
                    row.user_id, AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME)
                ),
                title=row.title,
                excerpt=row.content[:EXCERPT_MAX_CHARS],
                status=row.status,
                comment_count=counts.get(row.id, 0),
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ]
        return PaginatedResponse[AdminSolutionOut](
            items=items, total=total, page=page, page_size=page_size
        )

    async def admin_get_solution(self, solution_id: uuid.UUID) -> AdminSolutionDetailOut:
        """题解管理详情（含正文；管理台与举报处理页按 id 直接打开）。"""
        row = await self._require_solution(solution_id)
        counts = await self.solutions.count_comments([row.id])
        authors = await self._author_briefs([row.user_id])
        titles = await self.problem_repo.get_titles([row.problem_id])
        return AdminSolutionDetailOut(
            id=row.id,
            problem=ProblemBrief(id=row.problem_id, title=titles.get(row.problem_id, "未知题目")),
            author=authors.get(
                row.user_id, AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME)
            ),
            title=row.title,
            excerpt=row.content[:EXCERPT_MAX_CHARS],
            status=row.status,
            comment_count=counts.get(row.id, 0),
            created_at=row.created_at,
            updated_at=row.updated_at,
            content=row.content,
        )

    async def admin_set_solution_status(self, solution_id: uuid.UUID, status: str) -> None:
        """下架 / 恢复（removed ⇄ published）；草稿不经管理端流转（作者自行发布）。"""
        row = await self._require_solution(solution_id)
        if row.status == SolutionStatus.DRAFT:
            raise APIError(RESOURCE_STATE_CONFLICT, "草稿题解仅作者可见，请由作者自行发布", 409)
        if row.status != status:
            row.status = status
            row.updated_at = utcnow()
            await self.db.flush()

    async def admin_set_comment_status(self, comment_id: uuid.UUID, is_deleted: bool) -> None:
        row = await self.comments.get_by_id(comment_id)
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "评论不存在", 404)
        if row.is_deleted != is_deleted:
            row.is_deleted = is_deleted
            row.updated_at = utcnow()
            await self.db.flush()

    async def admin_get_comment(self, comment_id: uuid.UUID) -> CommentAdminOut:
        """评论管理上下文（举报处理页定位所属题解，community.md）。"""
        row = await self.comments.get_by_id(comment_id)
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "评论不存在", 404)
        return CommentAdminOut(
            id=row.id,
            target_type=row.target_type,
            target_id=row.target_id,
            content=row.content,
            is_deleted=row.is_deleted,
            created_at=row.created_at,
        )

    async def admin_list_code_shares(
        self,
        page: int,
        page_size: int,
        status: str | None,
        keyword: str | None,
        language: str | None,
    ) -> PaginatedResponse[AdminCodeShareOut]:
        rows, total = await self.code_shares.list_admin(page, page_size, status, keyword, language)
        authors = await self._author_briefs([r.user_id for r in rows])
        items = [
            AdminCodeShareOut(
                id=row.id,
                author=authors.get(
                    row.user_id, AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME)
                ),
                title=row.title,
                language=row.language,
                excerpt=_code_share_excerpt(row),
                status=row.status,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ]
        return PaginatedResponse[AdminCodeShareOut](
            items=items, total=total, page=page, page_size=page_size
        )

    async def admin_get_code_share(self, share_id: uuid.UUID) -> AdminCodeShareDetailOut:
        """代码分享管理详情（含说明与代码；管理台与举报处理页按 id 直接打开）。"""
        row = await self._require_code_share(share_id)
        authors = await self._author_briefs([row.user_id])
        return AdminCodeShareDetailOut(
            id=row.id,
            author=authors.get(
                row.user_id, AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME)
            ),
            title=row.title,
            language=row.language,
            excerpt=_code_share_excerpt(row),
            status=row.status,
            created_at=row.created_at,
            updated_at=row.updated_at,
            description=row.description,
            code=row.code,
        )

    async def admin_set_code_share_status(self, share_id: uuid.UUID, status: str) -> None:
        """下架 / 恢复（removed ⇄ published）。"""
        row = await self._require_code_share(share_id)
        if row.status != status:
            row.status = status
            row.updated_at = utcnow()
            await self.db.flush()
