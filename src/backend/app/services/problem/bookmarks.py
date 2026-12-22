"""个人错题本：收藏状态与列表装配。"""
from __future__ import annotations

import uuid

from app.access import GATE_ORG, GATE_VISIBILITY
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.schemas.problem import AvailableBookmark, BookmarkItem, LockedBookmark, ProblemDetail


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
            keyword=keyword,
            page=page,
            page_size=page_size,
        )
        routes = await self.practice_routes(user, {row.id for row in rows})
        items: list[BookmarkItem] = [
            AvailableBookmark.model_validate(row) if row.id in routes
            else LockedBookmark(id=row.id, title=row.title)
            for row in rows
        ]
        available = [item for item in items if isinstance(item, AvailableBookmark)]
        await self.attach_counters(available)
        await self.attach_solve_status(available, user)
        await self.attach_tags(available)
        return items, total

    async def practice_routes(
        self, user: object, ids: set[uuid.UUID]
    ) -> dict[uuid.UUID, uuid.UUID | None]:
        if not ids:
            return {}
        visible = await self._policy.visibility_filter(await self._actor_for(user), include_org=True)
        problems, refs = await self.bookmarks.practice_candidates(user.id, ids)
        allowed = await self.role_service.active_team_ids(user.id, {tid for _, tid in refs})
        teams = {}
        for pid, tid in refs:
            if tid in allowed:
                teams.setdefault(pid, tid)
        return self._policy.practice_routes(visible, problems, teams)

    async def practice_detail(self, user: object, problem_id: uuid.UUID) -> ProblemDetail:
        routes = await self.practice_routes(user, {problem_id})
        if problem_id not in routes:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        team_id = routes[problem_id]
        gates = frozenset({GATE_ORG, GATE_VISIBILITY}) if team_id else frozenset()
        detail = await self.get_detail_view(problem_id, user, gates=gates)
        detail.practice_team_id = team_id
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