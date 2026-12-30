"""团队比赛用例：列表、创建、上下文门、报名、看题、交题、榜单、管理动作。"""
from __future__ import annotations

import uuid

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import SubmissionStatus
from app.models.contest import Contest
from app.models.user import User
from app.schemas.contest import (
    AnnouncementUpdate,
    BoardOut,
    ContestDelayStart,
    ContestDetail,
    ContestExtend,
    ContestSubmissionItem,
    ContestSummary,
    ContestUpdate,
    FreezeTimeUpdate,
    ScoreboardShowOut,
)
from app.schemas.problem import ProblemDetail
from app.schemas.team import TeamContestCreate
from app.services.team.scope import TeamScopedCases


class TeamContestCases(TeamScopedCases):
    def __init__(self, db, *, contests, team_roles) -> None:
        super().__init__(db, team_roles=team_roles)
        self.contests = contests

    async def count_team_contests(self, team_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
        return await self.contests.count_team_contests(team_ids)

    async def admin_list_contests(
        self, team_id: uuid.UUID, *, keyword: str | None, status: str | None,
        page: int, page_size: int,
    ) -> tuple[list[ContestSummary], int]:
        return await self.contests.list_team_contests(
            team_id, page=page, page_size=page_size, status=status, keyword=keyword,
            include_unlisted=True,
        )

    # ---------------- 团队比赛 ----------------

    async def list_contests(
        self,
        user: User,
        team_id: uuid.UUID,
        *,
        keyword: str | None,
        status: str | None,
        page: int,
        page_size: int,
        manage: bool = False,
    ) -> tuple[list[ContestSummary], int]:
        """团队普通列表不展示隐藏比赛；管理视角须显式检查团队管理角色。"""
        if manage:
            await self.require_manager(user, team_id)
        else:
            await self.require_member(user, team_id)
        return await self.contests.list_team_contests(
            team_id, page=page, page_size=page_size, status=status, keyword=keyword,
            include_unlisted=manage,
        )

    async def create_contest(
        self, user: User, team_id: uuid.UUID, body: TeamContestCreate
    ) -> ContestSummary:
        """创建团队比赛（team_creator / team_admin；contest_type='team'）。

        编排候选为已发布的全站公开题和本团队已引用题；
        详情 / 报名 / 看题 / 交题走团队上下文端点（归属校验后复用比赛装配）。
        """
        await self.require_manager(user, team_id)
        return await self.contests.create_team_contest(user, team_id, body)

    async def _team_contest_or_404(self, team_id: uuid.UUID, contest_id: uuid.UUID) -> Contest:
        contest = await self.contests.get_by_id(contest_id)
        if contest is None or contest.team_id != team_id:
            raise APIError(RESOURCE_NOT_FOUND, "比赛不在该团队中", 404)
        return contest

    async def require_team_contest(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, *, manager: bool = False
    ) -> Contest:
        """团队比赛上下文门：成员（或管理员）+ 归属校验。"""
        if manager:
            await self.require_manager(user, team_id)
        else:
            await self.require_member(user, team_id)
        return await self._team_contest_or_404(team_id, contest_id)

    async def get_contest_detail(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID
    ) -> ContestDetail:
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.get_detail(contest_id, user)

    async def register_contest(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, identifier: str | None = None,
    ) -> None:
        await self.require_team_contest(user, team_id, contest_id)
        await self.contests.register(user, contest_id, identifier)

    async def update_participant_identifier(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, identifier: str,
    ) -> None:
        await self.require_team_contest(user, team_id, contest_id)
        await self.contests.update_participant_identifier(user, contest_id, identifier)

    async def list_registrations(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, *, page: int,
        page_size: int, keyword: str | None,
    ):
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.list_admin_registrations(contest_id, page=page, page_size=page_size, keyword=keyword)

    async def list_contest_problems(self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID):
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.list_problems(user, contest_id)

    async def search_contest_problems(
        self,
        user: User,
        team_id: uuid.UUID,
        contest_id: uuid.UUID,
        *,
        keyword: str | None,
        page: int,
        page_size: int,
        org_only: bool = False,
    ):
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.search_arrangeable_problems(
            user, contest_id=contest_id, keyword=keyword, page=page, page_size=page_size, org_only=org_only
        )

    async def get_contest_problem_detail(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemDetail:
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.get_problem_detail(user, contest_id, problem_id)

    async def run_contest_problem_code(self, user, team_id, contest_id, problem_id, body):
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.run_problem_code(user, contest_id, problem_id, body)

    async def submit_contest_problem(
        self,
        user: User,
        team_id: uuid.UUID,
        contest_id: uuid.UUID,
        problem_id: uuid.UUID,
        *,
        language: str,
        code: str,
        test_only: bool = False,
    ):
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.submit_problem(
            user, contest_id, problem_id, language=language, code=code, test_only=test_only
        )

    async def get_contest_board(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, *, reveal: bool = False
    ) -> BoardOut:
        await self.require_team_contest(user, team_id, contest_id, manager=reveal)
        return await self.contests.board(contest_id, user, reveal=reveal)

    async def list_contest_cell_accepted(
        self,
        user: User,
        team_id: uuid.UUID,
        contest_id: uuid.UUID,
        cell_user_id: uuid.UUID,
        problem_id: uuid.UUID,
    ) -> list[ContestSubmissionItem]:
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.cell_submissions(user, contest_id, cell_user_id, problem_id)

    async def list_contest_submissions(
        self,
        user: User,
        team_id: uuid.UUID,
        contest_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        keyword: str | None,
        language: str | None,
        status: SubmissionStatus | None,
        problem_id: uuid.UUID | None,
    ):
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.list_submissions(
            user, contest_id, page=page, page_size=page_size,
            keyword=keyword, language=language, status=status, problem_id=problem_id,
        )

    async def get_contest_submission(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, submission_id: uuid.UUID
    ):
        await self.require_team_contest(user, team_id, contest_id)
        return await self.contests.get_submission_detail(user, contest_id, submission_id)

    async def update_contest(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, body: ContestUpdate
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.update(contest_id, user, body)

    async def unfreeze_contest(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.unfreeze(user, contest_id)

    async def update_contest_announcement(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, body: AnnouncementUpdate
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.update_announcement(user, contest_id, body)

    async def delay_contest_start(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, body: ContestDelayStart
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.delay_start(user, contest_id, body)

    async def extend_contest(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, body: ContestExtend
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.extend(user, contest_id, body)

    async def update_contest_freeze_time(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID, body: FreezeTimeUpdate
    ) -> ContestSummary:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.update_freeze_time(user, contest_id, body)

    async def get_contest_scoreboard_show(
        self, user: User, team_id: uuid.UUID, contest_id: uuid.UUID
    ) -> ScoreboardShowOut:
        await self.require_team_contest(user, team_id, contest_id, manager=True)
        return await self.contests.scoreboard_show(user, contest_id)