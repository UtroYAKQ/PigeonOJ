from __future__ import annotations
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.exceptions import (
    APIError,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    RoleLevel,
)
from app.models.user import User
from app.repositories.admin import ReportRepository
from app.repositories.inbox import InboxRepository
from app.repositories.community import (
    PlazaPostRepository,
    CommentRepository,
    SolutionRepository,
)
from app.repositories.follow import VISIBLE_USER_STATUSES
from app.repositories.problem import ProblemRepository
from app.repositories.user import UserRepository
from app.access import require_team_role
from app.access.ports import TeamRolePort
from app.services.actor_scope import ActorScope
from app.services.roles import RoleService
from app.schemas.community import (
    AuthorBrief,
)
from app.services.ports import ContestAccessPort
from app.services.problem import ProblemDetailData, ProblemService
from app.services.system_config import ConfigService
from app.services.community.support import FEATURE_SWITCHES_KEY


class CommunityBase(ActorScope):
    def __init__(
        self,
        db: AsyncSession,
        problems: ProblemService,
        config: ConfigService,
        *,
        team_roles: TeamRolePort | None = None,
        contest_access: ContestAccessPort | None = None,
    ) -> None:
        self.db = db
        self.inbox = InboxRepository(db)
        self.role_service = RoleService(db)
        self.problems = problems
        self.config = config
        self._contest_access = contest_access
        self.solutions = SolutionRepository(db)
        self.comments = CommentRepository(db)
        self.plaza_posts = PlazaPostRepository(db)
        self.reports = ReportRepository(db)
        # 作者摘要 / 题目标题装配所需的邻域仓储（构造期装配，方法体不自构）
        self.users = UserRepository(db)
        self._team_roles = team_roles or RoleService(db)
        self.problem_repo = ProblemRepository(db)
        self._init_actor_scope(
            global_roles=self.role_service,
            team_roles=self._team_roles,
        )

    def _require_contest_access(self) -> ContestAccessPort:
        if self._contest_access is None:
            raise RuntimeError("CommunityService 未装配 ContestAccessPort（请经 deps Provider 构造）")
        return self._contest_access

    async def _feature_enabled(self, name: str) -> bool:
        raw = await self.config.get_value("community", FEATURE_SWITCHES_KEY, {})
        if isinstance(raw, dict):
            return bool(raw.get(name, True))
        return True


    async def _require_team_member(self, user: User, team_id: uuid.UUID) -> None:
        """团队薄引用题只读回源门控：仅团队任意角色可读源题题解。"""
        await require_team_role(
            await self._actor_for(user), team_id, level=RoleLevel.MEMBER
        )

    async def _require_problem_readable(
        self,
        problem_id: uuid.UUID,
        user: User | None,
        *,
        allow_team_source: bool = False,
    ) -> ProblemDetailData:
        """题解 / 评论的一切读写先过题目可见性检查。

        平台不做「题目被进行中比赛引用即全站隐藏」的门禁：比赛上下文的题解页由前端
        在比赛结束前拦截，其他入口（题库 / 题单 / 错题本 / 团队等）正常开放。

        团队薄引用题（team_id 非空）：只读场景（allow_team_source）经团队成员门控后
        回源到 source_problem_id 读取源题题解；写场景维持契约禁止（2003）。
        """
        # 详情装配内部已完成存在性与可见性校验，不再先 get_by_id 再 get_detail
        # 重复加载题面（单请求两次大字段查询）。
        return await self.problems.get_detail(problem_id, user)

    async def _require_solutions_enabled(self) -> None:
        if not await self._feature_enabled("solutions"):
            raise APIError(RESOURCE_STATE_CONFLICT, "题解功能未开放", 409)

    async def _require_comments_enabled(self) -> None:
        if not await self._feature_enabled("comments"):
            raise APIError(RESOURCE_STATE_CONFLICT, "评论功能未开放", 409)

    async def _require_plaza_enabled(self) -> None:
        if not await self._feature_enabled("plaza"):
            raise APIError(RESOURCE_STATE_CONFLICT, "广场功能未开放", 409)

    async def _require_visible_author(self, user_id: uuid.UUID) -> None:
        """对外主页聚合的入口门：作者须为 active / frozen，否则 404。"""
        user = await self.users.get_by_id(user_id)
        if user is None or user.status not in VISIBLE_USER_STATUSES:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)

    async def _author_briefs(
        self, user_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, AuthorBrief]:
        rows = await self.users.get_briefs(list(dict.fromkeys(user_ids)))
        return {u.id: AuthorBrief.model_validate(u) for u in rows}
