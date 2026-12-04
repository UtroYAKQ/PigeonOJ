"""组合入口：按子域 mixin 组合。"""
from app.services.user.admin import UserAdminCases
from app.services.user.auth_base import AuthBase
from app.services.user.auth_cases import AuthCases
from app.services.user.base import UserBase
from app.services.user.problem_entry import UserProblemEntryCases
from app.services.user.profile import UserProfileCases
from app.services.user.stats import UserStatsCases


class UserService(
    UserBase, UserProfileCases, UserStatsCases, UserProblemEntryCases, UserAdminCases
):
    pass


class AuthService(AuthBase, AuthCases):
    pass