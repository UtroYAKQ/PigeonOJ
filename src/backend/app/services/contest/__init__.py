"""比赛：应用服务 + 领域计分规则。"""
from app.services.contest.board import _board_cache_key
from app.services.contest.service import ContestService

__all__ = ["ContestService", "_board_cache_key"]