"""个人错题本：收藏状态与列表装配。"""
from __future__ import annotations

import uuid
from datetime import datetime

from app.access import Action, PracticeEligibilityFilter, ProblemGrant
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.schemas.problem import AvailableBookmark, BookmarkItem, LockedBookmark, ProblemDetail
from app.utils.datetime import utcnow


class ProblemBookmarkCases:
    async def list_bookmarks_page(
        self,
        user: object,
        *,
        keyword: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[BookmarkItem], int]:
        user_id = user.id
        rows, total = await self.bookmarks.list_page(
            user_id,
            criteria=await self.practice_filter(user),
            keyword=keyword,
            page=page,
            page_size=page_size,
        )
        items: list[BookmarkItem] = [
            AvailableBookmark.model_validate(row) if row.practicable
            else LockedBookmark(id=row.id, title=row.title)
            for row in rows
        ]
        available = [item for item in items if isinstance(item, AvailableBookmark)]
        await self.attach_counters(available)
        await self.attach_solve_status(available, user)
        await self.attach_tags(available)
        return items, total

    async def practice_filter(
        self, user: object, *, now: datetime | None = None,
    ) -> PracticeEligibilityFilter:
        now = now if now is not None else utcnow()
        visible = await self._policy.visibility_filter(await self._actor_for(user), include_org=True)
        return PracticeEligibilityFilter(visibility=visible, now=now)

    async def practice_routes(self, user: object, ids: set[uuid.UUID]) -> dict[uuid.UUID, frozenset[str]]:
        if not ids:
            return {}
        criteria = await self.practice_filter(user)
        available = await self.problem_access.practice_candidates(criteria, ids)
        return self._policy.practice_routes(available)

    async def practice_grant(self, user: object, problem_id: uuid.UUID, action: Action) -> ProblemGrant:
        routes = await self.practice_routes(user, {problem_id})
        if problem_id not in routes:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        return ProblemGrant(user.id, problem_id, action, routes[problem_id], personal=True)

    async def practice_detail(self, user: object, problem_id: uuid.UUID) -> ProblemDetail:
        grant = await self.practice_grant(user, problem_id, Action.VIEW)
        detail = await self.get_detail_view(problem_id, user, grant=grant)
        detail.can_view_editorial = detail.can_view_editorial and not grant.gates
        return detail

    async def get_bookmark_status(self, user: object | None, problem_id: uuid.UUID) -> bool:
        user_id = getattr(user, "id", None)
        if user_id is None:
            return False
        return await self.bookmarks.exists(user_id, problem_id)

    async def add_bookmark(self, user: object, problem_id: uuid.UUID) -> None:
        """收藏到错题本：先过题目可见性门（不可用 404），再幂等写入。"""
        if problem_id not in await self.practice_routes(user, {problem_id}):
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        await self.bookmarks.add(user.id, problem_id)

    async def remove_bookmark(self, user: object, problem_id: uuid.UUID) -> None:
        user_id = getattr(user, "id", None)
        if user_id is None:
            return
        await self.bookmarks.remove(user_id, problem_id)