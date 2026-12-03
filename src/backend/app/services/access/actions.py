"""权限动作枚举：新增业务权限时在此扩展，不在调用点散落字符串。"""
from __future__ import annotations

from enum import StrEnum


class Action(StrEnum):
    VIEW = "view"
    LIST = "list"
    MANAGE = "manage"
    SUBMIT = "submit"
    BOOKMARK = "bookmark"
    COMMENT = "comment"
    VIEW_EDITORIAL = "view_editorial"
    EXPORT = "export"