"""组合入口：按子域 mixin 组合。"""
from app.services.team.applications import TeamApplicationCases
from app.services.team.base import TeamBase
from app.services.team.crud import TeamCrudCases
from app.services.team.invites import TeamInviteCases
from app.services.team.members import TeamMemberCases
from app.services.team.queries import TeamQueryCases
from app.services.team.views import TeamViewCases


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