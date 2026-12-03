"""组合入口：按子域 mixin 组合。"""
from app.services.contest.base import ContestBase
from app.services.contest.board import ContestBoardCases
from app.services.contest.management import ContestManagementCases
from app.services.contest.queries import ContestQueryCases
from app.services.contest.registration import ContestRegistrationCases
from app.services.contest.submissions import ContestSubmissionCases


class ContestService(
    ContestBase,
    ContestQueryCases,
    ContestSubmissionCases,
    ContestRegistrationCases,
    ContestManagementCases,
    ContestBoardCases,
):
    pass
