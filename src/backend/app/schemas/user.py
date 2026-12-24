"""用户模块请求 / 响应 Schema（pydantic v2，docs/contracts.md §4）。

包含认证（注册 / 登录 / 找回密码等）与用户中心两组契约；
数据形状与 docs/contracts.md §4 对齐；返回用户对象一律排除 password 字段。
"""
from __future__ import annotations

import uuid
from datetime import datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.enums import EditorFontFamily, EditorTheme, Theme, UserStatus


class UserPublic(BaseModel):
    """对外用户对象（无 password；roles 由 user_roles 聚合，见 docs/architecture.md）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    email_verified: bool
    nickname: str
    avatar_url: str | None
    signature: str | None
    affiliation: str | None = None
    theme: Theme
    editor_font_size: int
    editor_font_family: EditorFontFamily
    editor_theme: EditorTheme
    status: UserStatus
    frozen_until: datetime | None = None
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime
    roles: list[str] = []


class UserLookupOut(BaseModel):
    """按邮箱精确查找的用户摘要（成员 / 管理员选择器，仅返回最小公开字段）。"""

    id: uuid.UUID
    email: str
    nickname: str
    avatar_url: str | None = None


class UserSocialItemOut(BaseModel):
    """关注 / 粉丝 / 用户搜索结果项（社交公开字段，不含邮箱与账号状态）。"""

    id: uuid.UUID
    nickname: str
    avatar_url: str | None = None
    signature: str | None = None
    # 关注发生时间；用户搜索结果无此值
    followed_at: datetime | None = None
    # 当前 viewer 是否关注该用户
    is_following: bool = False
    # 该用户是否关注当前 viewer（用于「互相关注 / 回关」）
    is_followed_by: bool = False
    is_self: bool = False


class FollowStateOut(BaseModel):
    """一次关注 / 取关后的目标用户关系状态与计数。"""

    is_following: bool
    is_followed_by: bool
    followers_count: int
    following_count: int


class UserPublicProfileOut(BaseModel):
    """对外个人主页资料（GET /users/{id}，匿名可访问）。

    只含公开社交字段与关系状态；不得携带邮箱、账号状态、登录信息或编辑器偏好
    （docs/contracts.md §4.5）。
    """

    id: uuid.UUID
    nickname: str
    avatar_url: str | None = None
    signature: str | None = None
    affiliation: str | None = None
    created_at: datetime
    followers_count: int
    following_count: int
    is_following: bool = False
    is_followed_by: bool = False
    is_self: bool = False


class LoginResult(BaseModel):
    """登录成功响应：会话 token + 用户公开信息。"""

    token: str
    user: UserPublic


class ProfileUpdate(BaseModel):
    nickname: str | None = None
    signature: str | None = None
    affiliation: str | None = Field(default=None, max_length=80)
    avatar_url: str | None = None
    theme: Theme | None = None
    editor_font_size: int | None = None
    editor_font_family: EditorFontFamily | None = None
    editor_theme: EditorTheme | None = None

    @field_validator("affiliation", mode="before")
    @classmethod
    def normalize_affiliation(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            if any(ch in "\x00\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029" for ch in value):
                raise ValueError("学校 / 机构须为单行文本")
            return value or None
        return value

    @field_validator("editor_font_size")
    @classmethod
    def validate_font_size(cls, value: int | None) -> int | None:
        if value is not None and not 11 <= value <= 24:
            raise ValueError("编辑器字号取值 11-24")
        return value


class PasswordConfirm(BaseModel):
    password: str


class SessionOut(BaseModel):
    """登录会话输出（current 由服务端比对当前请求 Token 后置位）。"""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    device_info: str | None = None
    ip_address: str | None = None
    location: str | None = None
    user_agent: str | None = None
    expires_at: datetime
    revoked_at: datetime | None = None
    last_active_at: datetime | None = None
    created_at: datetime
    current: bool = False
    online: bool = False

    @field_validator("ip_address", mode="before")
    @classmethod
    def coerce_ip(cls, v):
        return str(v) if v is not None else None


class ActivityDayOut(BaseModel):
    """热力图单日数据（日期按 Asia/Shanghai 本地日切分）。"""

    date: str
    submissions: int
    accepted: int


class RecentSubmissionOut(BaseModel):
    """个人最近提交摘要。"""

    locked: bool = False

    id: str
    problem_id: str
    problem_title: str | None
    context_type: str
    submit_type: str
    contest_phase: str | None
    status: str
    language: str
    created_at: str


class TagStatOut(BaseModel):
    """标签维度做题分布。"""

    tag: str
    color: str | None = None
    attempted: int
    solved: int


class LanguageStatOut(BaseModel):
    """语言维度提交分布。"""

    language: str
    count: int


class UserStatsSummaryOut(BaseModel):
    """个人主页汇总（历史累计，提交口径排除验题；active_days 为近 365 天活跃天数）。"""

    solved_problems: int
    total_submissions: int
    accepted_submissions: int
    pass_rate: float
    active_days: int
    bookmark_count: int
    contest_count: int


class UserStatsOut(BaseModel):
    """个人做题统计：汇总 + 近一年每日活跃 + 最近提交 / 标签 / 语言分布。"""

    summary: UserStatsSummaryOut
    activity: list[ActivityDayOut] = []

    tag_stats: list[TagStatOut] = []
    language_stats: list[LanguageStatOut] = []


class UserPublicSummaryOut(BaseModel):
    """对外主页做题汇总（公开聚合口径，不含错题本 / 参赛等私有统计）。"""

    solved_problems: int
    total_submissions: int
    accepted_submissions: int
    pass_rate: float
    active_days: int


class UserPublicActivityOut(BaseModel):
    """对外主页「题海星图」数据（GET /users/{id}/activity）。

    仅为每日提交 / 通过的聚合计数，不含提交内容、题目、代码等明细。
    """

    summary: UserPublicSummaryOut
    activity: list[ActivityDayOut] = []


# ---- 认证（原 auth 模块，docs/contracts.md §4 /auth* 端点） ----


class EmailCodeRequest(BaseModel):
    email: str
    purpose: Literal["register", "reset_password", "change_email"]


class RegisterRequest(BaseModel):
    email: str
    # 邮箱验证开启（email.verify_enabled）时必填；关闭时可缺省（docs/contracts.md §4）
    code: str = ""
    password: str
    nickname: str = Field(max_length=64)


class LoginRequest(BaseModel):
    email: str
    password: str


class ResetPasswordRequest(BaseModel):
    email: str
    code: str
    new_password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class ChangeEmailRequest(BaseModel):
    new_email: str
    code: str
