"""组合入口：按子域 mixin 组合。"""
from app.services.user.admin import UserAdminCases
from app.services.user.auth_base import AuthBase
from app.services.user.auth_cases import AuthCases
from app.services.user.base import UserBase
from app.services.user.profile import UserProfileCases


class UserService(UserBase, UserProfileCases, UserAdminCases):
    pass


class AuthService(AuthBase, AuthCases):
    pass