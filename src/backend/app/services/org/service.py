"""组合入口：按子域 mixin 组合。"""
from app.services.org.admin import OrgAdminCases
from app.services.org.base import OrgBase
from app.services.org.crud import OrgCrudCases
from app.services.org.members import OrgMemberCases
from app.services.org.problems import OrgProblemCases
from app.services.org.teams import OrgTeamCases


class OrgService(
    OrgBase,
    OrgCrudCases,
    OrgMemberCases,
    OrgTeamCases,
    OrgProblemCases,
    OrgAdminCases,
):
    pass