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


class LoginResult(BaseModel):
    """登录成功响应：会话 token + 用户公开信息。"""

    token: str
    user: UserPublic


class ProfileUpdate(BaseModel):
    nickname: str | None = None
    signature: str | None = None
    avatar_url: str | None = None
    theme: Theme | None = None
    editor_font_size: int | None = None
    editor_font_family: EditorFontFamily | None = None
    editor_theme: EditorTheme | None = None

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
