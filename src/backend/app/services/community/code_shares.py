from __future__ import annotations
import uuid
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    AUTH_NOT_LOGGED_IN,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    CodeShareLanguage,
    CodeShareStatus,
)
from app.models.community import CodeShare
from app.models.user import User
from app.schemas.community import (
    AuthorBrief,
    CodeShareCreate,
    CodeShareDetail,
    CodeShareSummary,
    CodeShareUpdate,
)
from app.utils.datetime import utcnow
from app.utils.pagination import PaginatedResponse
from app.services.community.common import (
    CODE_SHARE_CREATE_COOLDOWN_SECONDS,
    _UNKNOWN_AUTHOR_NICKNAME,
    _claim_cooldown,
    _code_share_excerpt,
)


class CodeShareCases:
    async def _require_code_share(self, share_id: uuid.UUID) -> CodeShare:
        row = await self.code_shares.get_by_id(share_id)
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "代码分享不存在", 404)
        return row

    async def _require_code_share_readable(self, row: CodeShare, user: User | None) -> None:
        """published 对所有人可见；removed 仅作者与 admin（404 不泄漏存在性）。"""
        if row.status == CodeShareStatus.PUBLISHED:
            return
        is_owner = user is not None and row.user_id == user.id
        if not is_owner and not await self._is_admin(user):
            raise APIError(RESOURCE_NOT_FOUND, "代码分享不存在", 404)

    async def _code_share_detail_out(self, row: CodeShare, author: AuthorBrief) -> CodeShareDetail:
        return CodeShareDetail(
            id=row.id,
            author=author,
            title=row.title,
            language=row.language,
            description_excerpt=_code_share_excerpt(row),
            status=row.status,
            created_at=row.created_at,
            updated_at=row.updated_at,
            description=row.description,
            code=row.code,
        )

    async def list_code_shares(
        self,
        user: User | None,
        page: int,
        page_size: int,
        keyword: str | None,
        language: str | None,
        mine: bool,
    ) -> PaginatedResponse[CodeShareSummary]:
        author_id = None
        if mine:
            if user is None:
                raise APIError(AUTH_NOT_LOGGED_IN, "查看我的分享需要登录", 401)
            author_id = user.id
        rows, total = await self.code_shares.list_public(
            page, page_size, keyword, language, author_id
        )
        authors = await self._author_briefs([r.user_id for r in rows])
        items = [
            CodeShareSummary(
                id=row.id,
                author=authors.get(
                    row.user_id, AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME)
                ),
                title=row.title,
                language=row.language,
                description_excerpt=_code_share_excerpt(row),
                status=row.status,
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ]
        return PaginatedResponse[CodeShareSummary](
            items=items, total=total, page=page, page_size=page_size
        )

    async def get_code_share(self, share_id: uuid.UUID, user: User | None) -> CodeShareDetail:
        row = await self._require_code_share(share_id)
        await self._require_code_share_readable(row, user)
        authors = await self._author_briefs([row.user_id])
        return await self._code_share_detail_out(
            row,
            author=authors.get(
                row.user_id, AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME)
            ),
        )

    async def create_code_share(self, user: User, body: CodeShareCreate) -> CodeShareDetail:
        await self._require_codes_enabled()
        await _claim_cooldown("code", user.id, CODE_SHARE_CREATE_COOLDOWN_SECONDS)
        row = await self.code_shares.create(
            CodeShare(
                user_id=user.id,
                title=body.title,
                description=body.description,
                language=CodeShareLanguage(body.language),
                code=body.code,
            )
        )
        return await self._code_share_detail_out(row, AuthorBrief.model_validate(user))

    async def update_code_share(
        self, share_id: uuid.UUID, user: User, body: CodeShareUpdate
    ) -> CodeShareDetail:
        """owner 编辑；admin 不经此端点改内容（治理走 admin status 端点）。"""
        await self._require_codes_enabled()
        row = await self._require_code_share(share_id)
        if row.user_id != user.id:
            raise APIError(AUTH_FORBIDDEN, "无权限操作他人分享", 403)
        if row.status == CodeShareStatus.REMOVED:
            raise APIError(RESOURCE_STATE_CONFLICT, "分享已下架，不可编辑", 409)
        if body.title is not None:
            row.title = body.title
        if body.language is not None:
            row.language = CodeShareLanguage(body.language)
        if body.code is not None:
            row.code = body.code
        if body.description is not None:
            row.description = body.description or None
        row.updated_at = utcnow()
        await self.db.flush()
        return await self._code_share_detail_out(row, AuthorBrief.model_validate(user))

    async def remove_code_share(self, share_id: uuid.UUID, user: User) -> None:
        """下架（owner / admin；幂等；恢复仅经 admin 端点）。"""
        await self._require_codes_enabled()
        row = await self._require_code_share(share_id)
        is_owner = row.user_id == user.id
        if not is_owner and not await self._is_admin(user):
            raise APIError(AUTH_FORBIDDEN, "无权限操作他人分享", 403)
        if row.status != CodeShareStatus.REMOVED:
            row.status = CodeShareStatus.REMOVED
            row.updated_at = utcnow()
            await self.db.flush()
