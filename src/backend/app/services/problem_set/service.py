"""组合入口：按子域 mixin 组合。"""
from app.services.problem_set.base import ProblemSetBase
from app.services.problem_set.crud import ProblemSetCrudCases
from app.services.problem_set.queries import ProblemSetQueryCases
from app.services.problem_set.submissions import ProblemSetSubmissionCases


class ProblemSetService(
    ProblemSetBase,
    ProblemSetQueryCases,
    ProblemSetSubmissionCases,
    ProblemSetCrudCases,
):
    pass
