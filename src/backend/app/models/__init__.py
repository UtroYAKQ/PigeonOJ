"""ORM 模型聚合包：import 本包即注册全部表到 Base.metadata。

alembic autogenerate 与测试建表都依赖本聚合；
每张业务表的归属文件见 docs/contracts/ 对应模块契约。
"""
from app.models import inbox  # noqa: F401
from app.models.code_draft import UserCodeDraft  # noqa: F401
from app.models.admin import Report  # noqa: F401
from app.models.audit import ExceptionLog, LoginLog, RequestLog  # noqa: F401
from app.models.community import PlazaPost, Comment, Solution  # noqa: F401
from app.models.contest import (  # noqa: F401
    Contest,
    ContestBoardSnapshot,
    ContestProblem,
    ContestRanking,
    ContestRegistration,
    VirtualParticipant,
    VirtualSession,
)
from app.models.judge import Submission, SubmissionTestCaseResult  # noqa: F401
from app.models.org import Organization, OrgMember  # noqa: F401
from app.models.problem import (  # noqa: F401
    Problem,
    ProblemCounter,
    ProblemTag,
    ProblemTagRelation,
    ProblemVerification,
    TestCase,
    UserProblemBookmark,
)
from app.models.system_config import SystemConfig  # noqa: F401
from app.models.problem_set import ProblemSet, ProblemSetItem  # noqa: F401
from app.models.team import (  # noqa: F401
    Team,
    TeamMember,
    TeamMemberApplication,
    TeamProblemRef,
    TeamUserProblemStat,
)
from app.models.user import Role, User, UserFollow, UserRole, UserSession  # noqa: F401

__all__ = [
    "Report",
    "Solution",
    "PlazaPost",
    "Comment",
    "ExceptionLog",
    "LoginLog",
    "RequestLog",
    "Submission",
    "SubmissionTestCaseResult",
    "Problem",
    "ProblemCounter",
    "ProblemTag",
    "ProblemTagRelation",
    "ProblemVerification",
    "TeamProblemRef",
    "TeamUserProblemStat",
    "TestCase",
    "UserProblemBookmark",
    "ProblemSet",
    "ProblemSetItem",
    "Team",
    "TeamMember",
    "TeamMemberApplication",
    "Organization",
    "OrgMember",
    "Contest",
    "ContestProblem",
    "ContestRegistration",
    "VirtualParticipant",
    "VirtualSession",
    "ContestRanking",
    "ContestBoardSnapshot",
    "SystemConfig",
    "Role",
    "User",
    "UserFollow",
    "UserRole",
    "UserSession",
]

from app.models.storage_catalog import StorageCatalogState, StorageObject, StorageReference  # noqa: F401
