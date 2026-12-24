from __future__ import annotations
import uuid
from app.core.exceptions import (
    APIError,
    AUTH_NOT_LOGGED_IN,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.access import AccessRequest, Action, PolicySet, SolutionPolicy, require
from app.enums import (
    SolutionStatus,
)
from app.models.community import Solution
from app.models.problem import Problem
from app.models.user import User
from app.schemas.community import (
    AuthorBrief,
    EditorialOut,
    SolutionCreate,
    SolutionDetail,
    SolutionSummary,
    SolutionUpdate,
)
from app.utils.datetime import utcnow
from app.services.community.support import (
    SOLUTION_CREATE_COOLDOWN_SECONDS,
    _UNKNOWN_AUTHOR_NICKNAME,
    _claim_cooldown,
    _solution_summary,
)


class SolutionCases:
    async def get_editorial(
        self,
        problem_id: uuid.UUID,
        user: User | None,
        contest_id: uuid.UUID | None = None,
    ) -> EditorialOut:
        detail = await self._require_problem_readable(problem_id, user, contest_id=contest_id)
        content = detail.content or detail.problem
        return EditorialOut(
            solution=content.solution,
            can_manage=detail.can_manage,
            can_create_solution=(
                user is not None
                and await self._can_read_direct_problem(detail.problem, user)
                and await self._feature_enabled("solutions")
            ),
        )

    async def list_solutions(
        self,
        problem_id: uuid.UUID,
        user: User | None,
        page: int,
        page_size: int,
        keyword: str | None,
        mine: bool,
        contest_id: uuid.UUID | None = None,
    ) -> tuple[list[SolutionSummary], int]:
        detail = await self._require_problem_readable(problem_id, user, contest_id=contest_id)
        author_id = None
        if mine:
            if user is None:
                raise APIError(AUTH_NOT_LOGGED_IN, "查看我的题解需要登录", 401)
            author_id = user.id
        rows, total = await self.solutions.list_for_problem(
            detail.problem.id, page, page_size, keyword, author_id
        )
        counts = await self.solutions.count_comments([r.id for r in rows])
        authors = await self._author_briefs([r.user_id for r in rows])
        items = [
            _solution_summary(
                row,
                authors.get(
                    row.user_id,
                    AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME),
                ),
                counts.get(row.id, 0),
            )
            for row in rows
        ]
        return items, total

    async def list_author_solutions(
        self, author_id: uuid.UUID, page: int, page_size: int
    ) -> tuple[list[SolutionSummary], int]:
        """对外主页：某作者的公开题解（仅 published 且题目全站公开可见）。"""
        await self._require_visible_author(author_id)
        rows, total = await self.solutions.list_by_author(author_id, page, page_size)
        counts = await self.solutions.count_comments([r.id for r in rows])
        authors = await self._author_briefs([r.user_id for r in rows])
        items = [
            _solution_summary(
                row,
                authors.get(
                    row.user_id,
                    AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME),
                ),
                counts.get(row.id, 0),
            )
            for row in rows
        ]
        return items, total

    async def _require_solution(self, solution_id: uuid.UUID) -> Solution:
        row = await self.solutions.get_by_id(solution_id)
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "题解不存在", 404)
        return row

    async def _require_solution_readable(
        self, row: Solution, user: User | None
    ) -> None:
        """published 对题目可见者开放；draft / removed 仅作者与 admin 可读（404 不泄漏存在性）。"""
        if row.status == SolutionStatus.PUBLISHED:
            return
        await require(
            PolicySet(SolutionPolicy()),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=row,
                action=Action.VIEW,
            ),
        )

    async def _solution_detail_out(
        self,
        row: Solution,
        comment_count: int,
        author: AuthorBrief,
        user: User | None,
        problem: Problem | None,
    ) -> SolutionDetail:
        summary = _solution_summary(row, author, comment_count)
        direct = await self._can_read_direct_problem(problem, user)
        published = row.status == SolutionStatus.PUBLISHED
        solutions_enabled = user is not None and await self._feature_enabled("solutions")
        actor = await self._actor_for(user)
        policy = PolicySet(SolutionPolicy())
        can_edit = solutions_enabled and row.status != SolutionStatus.REMOVED and (
            await policy.decide(AccessRequest(actor=actor, resource=row, action=Action.MANAGE))
        ).allowed
        can_remove = solutions_enabled and (
            await policy.decide(AccessRequest(actor=actor, resource=row, action=Action.MODERATE))
        ).allowed
        return SolutionDetail(
            **summary.model_dump(),
            content=row.content,
            can_view_comments=direct,
            can_comment=(
                direct and user is not None and published and await self._feature_enabled("comments")
            ),
            can_report=direct and user is not None and row.user_id != user.id and published,
            can_edit=can_edit,
            can_remove=can_remove,
        )

    async def get_solution(
        self,
        solution_id: uuid.UUID,
        user: User | None,
        contest_id: uuid.UUID | None = None,
    ) -> SolutionDetail:
        row = await self._require_solution(solution_id)
        detail = await self._require_problem_readable(row.problem_id, user, contest_id=contest_id)
        await self._require_solution_readable(row, user)
        counts = await self.solutions.count_comments([row.id])
        authors = await self._author_briefs([row.user_id])
        return await self._solution_detail_out(
            row,
            counts.get(row.id, 0),
            authors.get(
                row.user_id, AuthorBrief(id=row.user_id, nickname=_UNKNOWN_AUTHOR_NICKNAME)
            ),
            user,
            detail.problem,
        )

    async def create_solution(
        self, problem_id: uuid.UUID, user: User, body: SolutionCreate
    ) -> SolutionDetail:
        await self._require_solutions_enabled()
        detail = await self._require_problem_readable(problem_id, user)
        await _claim_cooldown("solution", user.id, SOLUTION_CREATE_COOLDOWN_SECONDS)
        row = await self.solutions.create(
            Solution(
                problem_id=problem_id,
                user_id=user.id,
                title=body.title,
                content=body.content,
                status=SolutionStatus.PUBLISHED,
            )
        )
        author = AuthorBrief.model_validate(user)
        return await self._solution_detail_out(row, 0, author, user, detail.problem)

    async def update_solution(
        self, solution_id: uuid.UUID, user: User, body: SolutionUpdate
    ) -> SolutionDetail:
        """owner 编辑；admin 不经此端点改内容（治理走 admin status 端点）。"""
        await self._require_solutions_enabled()
        row = await self._require_solution(solution_id)
        await require(
            PolicySet(SolutionPolicy()),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=row,
                action=Action.MANAGE,
            ),
        )
        if row.status == SolutionStatus.REMOVED:
            raise APIError(RESOURCE_STATE_CONFLICT, "题解已下架，不可编辑", 409)
        if body.title is not None:
            row.title = body.title
        if body.content is not None:
            row.content = body.content
        row.updated_at = utcnow()
        await self.db.flush()
        counts = await self.solutions.count_comments([row.id])
        return await self._solution_detail_out(
            row, counts.get(row.id, 0), AuthorBrief.model_validate(user), user,
            await self.problem_repo.get_by_id(row.problem_id),
        )

    async def remove_solution(self, solution_id: uuid.UUID, user: User) -> None:
        """下架（owner / admin；幂等；恢复仅经 admin 端点）。"""
        await self._require_solutions_enabled()
        row = await self._require_solution(solution_id)
        await require(
            PolicySet(SolutionPolicy()),
            AccessRequest(
                actor=await self._actor_for(user),
                resource=row,
                action=Action.MODERATE,
            ),
        )
        if row.status != SolutionStatus.REMOVED:
            row.status = SolutionStatus.REMOVED
            row.updated_at = utcnow()
            await self.db.flush()
