"""组合入口：按子域 mixin 组合。"""
from app.services.org.base import OrgBase
from app.services.org.cases import (
    OrgCrudCases,
    OrgMemberCases,
    OrgProblemCases,
    OrgProblemSetCases,
    OrgTeamCases,
)
from app.services.org.queries import OrgAdminCases, OrgQueryCases, OrgViewCases


class OrgService(
    OrgBase,
    OrgViewCases,
    OrgQueryCases,
    OrgCrudCases,
    OrgMemberCases,
    OrgTeamCases,
    OrgProblemCases,
    OrgProblemSetCases,
    OrgAdminCases,
):
    pass