"""组合入口：按子域 mixin 组合。"""
from app.services.problem.base import ProblemBase
from app.services.problem.bookmarks import ProblemBookmarkCases
from app.services.problem.cases import ProblemCaseCases
from app.services.problem.crud import ProblemCrudCases
from app.services.problem.organization import ProblemOrgCases
from app.services.problem.verify_cases import ProblemVerifyCases
from app.services.problem.views import ProblemViewCases


class ProblemService(
    ProblemBase,
    ProblemViewCases,
    ProblemCrudCases,
    ProblemBookmarkCases,
    ProblemOrgCases,
    ProblemCaseCases,
    ProblemVerifyCases,
):
    pass