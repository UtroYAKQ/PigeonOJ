"""管理后台团队视图：团队基础信息与各域资源计数。"""
from __future__ import annotations
import uuid
from app.services.contest.team import TeamContestCases
from app.services.problem.team import TeamProblemCases
from app.services.problem_set.team import TeamProblemSetCases
from app.services.team import TeamService
from app.services.team.homework import HomeworkCases
from app.schemas.team import TeamAdminDetail, TeamAdminSummary

class TeamAdminService:
    """管理后台团队视图：团队基础信息 + 各域团队用例汇总。"""

    def __init__(
        self,
        teams: TeamService,
        problem_team: TeamProblemCases,
        set_team: TeamProblemSetCases,
        contest_team: TeamContestCases,
        homework_team: HomeworkCases,
    ) -> None:
        self.teams = teams
        self.problem_team = problem_team
        self.set_team = set_team
        self.contest_team = contest_team
        self.homework_team = homework_team

    async def list_teams(
        self,
        page: int,
        page_size: int,
        keyword: str | None = None,
        status: object | None = None,
        *,
        org_name: str | None = None,
    ) -> tuple[list[TeamAdminSummary], int]:
        """团队管理列表（admin 全量，含已解散）：一次装配资源计数。"""
        items, total = await self.teams.admin_list_teams(
            page, page_size, keyword, status, org_name=org_name,
        )
        await self._fill_counts(items)
        return items, total

    async def get_team(self, team_id: uuid.UUID) -> TeamAdminDetail:
        """团队管理详情（admin 免成员校验，含已解散团队）：附资源计数。"""
        detail = await self.teams.admin_get_detail(team_id)
        await self._fill_counts([detail])
        return detail

    async def _fill_counts(self, items: list) -> None:
        ids = [item.id for item in items]
        problem_counts = await self.problem_team.count_team_refs(ids)
        set_counts = await self.set_team.count_by_teams(ids)
        contest_counts = await self.contest_team.count_team_contests(ids)
        homework_counts = await self.homework_team.count_team_homeworks(ids)
        for item in items:
            item.problem_count = problem_counts.get(item.id, 0)
            item.problem_set_count = set_counts.get(item.id, 0)
            item.contest_count = contest_counts.get(item.id, 0)
            item.homework_count = homework_counts.get(item.id, 0)
