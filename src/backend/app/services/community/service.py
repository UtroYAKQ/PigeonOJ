from app.services.community.admin import CommunityAdminCases
from app.services.community.base import CommunityBase
from app.services.community.code_shares import CodeShareCases
from app.services.community.comments import CommentCases
from app.services.community.reports import ReportCases
from app.services.community.solutions import SolutionCases


class CommunityService(
    CommunityBase,
    SolutionCases,
    CommentCases,
    CodeShareCases,
    ReportCases,
    CommunityAdminCases,
):
    """社区门面：题解 / 评论 / 代码广场 / 举报（用例按包内模块划分）。"""
