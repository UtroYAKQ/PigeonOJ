"""用户域常量与日志器。"""
from __future__ import annotations

import logging

from app.enums import UserStatus

logger = logging.getLogger(__name__)
VALID_STATUS = {s.value for s in UserStatus}
SESSION_TTL_DAYS = 30  # 会话有效期（天）
SESSION_ACTIVE_THROTTLE_SECONDS = 300  # 会话活跃回写节流窗口（秒）；「在线」判定同窗口
ONLINE_WINDOW_SECONDS = 600  # 在线用户面板窗口（秒）：节流 5min + 在线判定 5min 缓冲
LOGIN_FAIL_WINDOW_SECONDS = 900  # 登录失败计数窗口（15 分钟）
LOGIN_FAIL_MAX = 5  # 触发临时冻结的失败次数
LOGIN_LOCK_SECONDS = 900  # 短时冻结时长（15 分钟，frozen_until 到期自动恢复）
MAX_FOLLOWING = 1000  # 单用户关注上限（防止批量关注刷量）
SOCIAL_RATE_WINDOW_SECONDS = 60  # 社交写操作 / 用户搜索频控窗口（秒）
SOCIAL_FOLLOW_RATE_MAX = 60  # 窗口内最多关注 / 取关次数
SOCIAL_SEARCH_RATE_MAX = 60  # 窗口内最多用户搜索次数
SOCIAL_SEARCH_LIMIT = 20  # 用户搜索结果上限