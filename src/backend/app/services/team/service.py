"""组合入口：按子域 mixin 组合。"""
from app.services.team.base import TeamBase
from app.services.team.cases import (
    TeamApplicationCases,
    TeamCrudCases,
    TeamInviteCases,
    TeamMemberCases,
)
from app.services.team.queries import TeamQueryCases, TeamViewCases


class TeamService(
    TeamBase,
    TeamViewCases,
    TeamQueryCases,
    TeamCrudCases,
    TeamInviteCases,
    TeamApplicationCases,
    TeamMemberCases,
):
    pass