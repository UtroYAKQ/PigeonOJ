"""跨上下文端口（消费方拥有接口，docs/architecture.md 依赖注入约定）。

端口只声明协作者契约，实现由 `app/api/deps.py` 装配；服务之间禁止在方法体内
互相构造（check_import_rules.py 规则 8 守护）。使用 `Protocol` 而非具体类，
使消费方不依赖提供方实现，也便于测试以替身替换组合图。
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Protocol, TYPE_CHECKING

from app.access import Action, Environment, PolicySet, PracticeEligibilityFilter, ProblemGrant, Scope
from app.enums import RuleType, SubmissionContextType
from app.schemas.problem import ProblemDetail

if TYPE_CHECKING:
    from app.services.problem.detail import ProblemDetailData


class SubmissionDispatchPort(Protocol):
    """提交收尾端口：先提交事务持久化，再派发判题作业（顺序不可调换）。"""

    async def dispatch(self, submission: object) -> None: ...


class SubmissionCreatePort(Protocol):
    """判题提交创建端口（仅创建待派发提交，不提交事务）。"""

    async def create(
        self, user: object, body: object, *, grant: ProblemGrant | None = None
    ) -> object: ...


class SubmissionDetailPort(Protocol):
    """提交详情装配端口（访问控制由调用方完成）。"""

    async def build_detail(self, submission: object) -> object: ...


class ContestAccessPort(Protocol):
    """比赛上下文授权端口：题解入口在未结束比赛中关闭。"""

    async def editorial_grant(
        self, user: object | None, contest_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemGrant: ...


class ContestHistoryAccessPort(Protocol):
    """当前比赛题面与本人提交记录资格，供本人评测结果的题名裁剪。"""

    async def authorize_my_problem_submissions(
        self, user: object, contest_id: uuid.UUID, problem_id: uuid.UUID,
    ) -> bool: ...


class ContestSubmissionPort(Protocol):
    """判题上下文端口：比赛交题创建（消费方拥有接口，docs/architecture.md 依赖注入约定）。"""

    async def create_contest_submission(
        self,
        user: object,
        *,
        contest_id: uuid.UUID,
        problem_id: uuid.UUID,
        language: str,
        code: str,
        contest_phase: str,
        rule_type: RuleType,
        virtual_session_id: uuid.UUID | None = None,
        submitted_at: datetime | None = None,
        context_type: str = SubmissionContextType.GLOBAL,
        context_org_id: uuid.UUID | None = None,
        context_team_id: uuid.UUID | None = None,
    ) -> object: ...


class ProblemDetailPort(Protocol):
    """题库只读装配端口（详情 / 组织视图 / 列表计数器与标签回填）。"""

    async def practice_routes(
        self, user: object, ids: set[uuid.UUID]
    ) -> dict[uuid.UUID, frozenset[str]]: ...

    async def practice_filter(
        self, user: object, *, now: datetime | None = None,
    ) -> PracticeEligibilityFilter: ...

    async def practice_grant(self, user: object, problem_id: uuid.UUID, action: Action) -> ProblemGrant: ...

    async def practice_detail(self, user: object, problem_id: uuid.UUID) -> ProblemDetail: ...

    async def create(
        self, user: object, body: object, *, org_id: uuid.UUID | None = None
    ) -> object: ...

    async def get_detail(
        self, problem_id: uuid.UUID, user: object | None, *,
        grant: ProblemGrant | None = None, environment: Environment | None = None,
        access: PolicySet | None = None, scope: Scope | None = None,
    ) -> ProblemDetailData: ...

    async def get_detail_view(
        self, problem_id: uuid.UUID, user: object | None, *,
        grant: ProblemGrant | None = None, environment: Environment | None = None,
        access: PolicySet | None = None, scope: Scope | None = None,
    ) -> ProblemDetail: ...

    async def get_org_problem_detail(
        self, org_id: uuid.UUID, problem_id: uuid.UUID, user: object | None
    ) -> object: ...

    async def list_org_problems(
        self,
        org_id: uuid.UUID,
        *,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[object], int]: ...

    async def verification_flags(self, problem_ids: list[uuid.UUID]) -> dict[uuid.UUID, bool]: ...

    async def attach_counters(self, summaries: list) -> None: ...

    async def attach_tags(self, summaries: list) -> None: ...

    async def attach_solve_status(self, summaries: list, viewer: object | None) -> None: ...


class ProblemVerificationPort(Protocol):
    """验题邀请端口（发起验题时复用题库上下文状态机）。"""

    async def init_verification(
        self, user: object, problem_id: uuid.UUID, invite_expires_hours: int | None
    ) -> object: ...

    async def authorize_verify_submission(
        self, user: object, problem_id: uuid.UUID, invite_token: str | None
    ) -> None: ...



class UserViewPort(Protocol):
    """用户公开视图装配端口（认证上下文组装登录返回）。"""

    async def to_public(self, user: object) -> object: ...


class JudgeCapacityPort(Protocol):
    """判题容量门（提交创建前查询全局 in-flight 是否已达上限）。"""

    async def has_capacity(self, max_concurrent: int) -> bool: ...


class SelfTestPort(Protocol):
    """自测运行端口（团队空间门控通过后复用判题自测链路）。"""

    async def create_order(
        self,
        user: object,
        problem_id: uuid.UUID,
        body: object,
        *,
        grant: ProblemGrant | None = None,
    ) -> object: ...

    async def run_once(self, order: object, user_id: uuid.UUID) -> object: ...
