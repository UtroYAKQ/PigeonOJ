"""组合入口：按子域 mixin 组合。"""
from app.services.problem.base import ProblemBase
from app.services.problem.bookmarks import ProblemBookmarkCases
from app.services.problem.crud import ProblemCrudCases
from app.services.problem.organization import ProblemOrganizationCases
from app.services.problem.queries import ProblemQueryCases
from app.services.problem.test_cases import ProblemTestCases
from app.services.problem.verification_cases import ProblemVerificationCases
from app.services.problem.views import ProblemViewCases


class ProblemService(
    ProblemBase,
    ProblemViewCases,
    ProblemQueryCases,
    ProblemCrudCases,
    ProblemBookmarkCases,
    ProblemOrganizationCases,
    ProblemTestCases,
    ProblemVerificationCases,
):
    pass