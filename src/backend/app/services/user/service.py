"""组合入口：按子域 mixin 组合。"""
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.ports import ProblemDetailPort
from app.services.user.admin import UserAdminCases
from app.services.user.auth_base import AuthBase
from app.services.user.auth_cases import AuthCases
from app.services.user.base import UserBase
from app.services.user.problem_entry import UserProblemEntryCases
from app.services.user.profile import UserProfileCases
from app.services.user.social import UserSocialCases
from app.services.user.stats import UserStatsCases, UserSubmissionCases


class UserService(UserBase, UserProfileCases, UserStatsCases, UserAdminCases, UserSocialCases):
    pass


class UserEntryService(UserBase, UserProblemEntryCases, UserSubmissionCases):
    """个人中心题目权限校验入口专用服务：构造期强制要求题目详情端口。"""

    def __init__(self, db: AsyncSession, *, problem_detail: ProblemDetailPort) -> None:
        if problem_detail is None:
            raise ValueError("UserEntryService 必须注入 ProblemDetailPort")
        super().__init__(db, problem_detail=problem_detail)


class AuthService(AuthBase, AuthCases):
    pass