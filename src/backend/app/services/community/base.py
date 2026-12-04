from __future__ import annotations
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.exceptions import (
    APIError,
    AUTH_FORBIDDEN,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
)
from app.enums import (
    RoleLevel,
)
from app.models.user import User
from app.repositories.admin import ReportRepository
from app.repositories.community import (
    CodeShareRepository,
    CommentRepository,
    SolutionRepository,
)
from app.repositories.problem import ProblemRepository
from app.repositories.user import UserRepository
from app.access import Actor
from app.access.ports import TeamRolePort
from app.services.roles import RoleService
from app.schemas.community import (
    AuthorBrief,
)
from app.services.problem import ProblemDetailData, ProblemService
from app.services.system_config import ConfigService
from app.services.community.constants import FEATURE_SWITCHES_KEY


class CommunityBase:
    def __init__(
        self,
        db: AsyncSession,
        problems: ProblemService,
        config: ConfigService,
        *,
        team_roles: TeamRolePort | None = None,
    ) -> None:
        self.db = db
        self.role_service = RoleService(db)
        self.problems = problems
        self.config = config
        self.solutions = SolutionRepository(db)
        self.comments = CommentRepository(db)
        self.code_shares = CodeShareRepository(db)
        self.reports = ReportRepository(db)
        # 作者摘要 / 题目标题装配所需的邻域仓储（构造期装配，方法体不自构）
        self.users = UserRepository(db)
        self._team_roles = team_roles or RoleService(db)
        self.problem_repo = ProblemRepository(db)

    async def _feature_enabled(self, name: str) -> bool:
        raw = await self.config.get_value("community", FEATURE_SWITCHES_KEY, {})
        if isinstance(raw, dict):
            return bool(raw.get(name, True))
        return True

    async def _is_site_admin(self, user: User | None) -> bool:
        if user is None:
            return False
        return (await Actor.load(user, global_roles=self.role_service)).is_admin

    async def _require_team_member(self, user: User, team_id: uuid.UUID) -> None:
        """团队薄引用题只读回源门控：仅团队任意角色可读源题题解。"""
        actor = await Actor.load(user, global_roles=self.role_service, team_roles=self._team_roles)
        if not await actor.has_team_roles(team_id, level=RoleLevel.MEMBER):
            raise APIError(AUTH_FORBIDDEN, "非团队成员", 403)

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
        problem = await self.problem_repo.get_by_id(problem_id)
        if problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        detail = await self.problems.get_detail(problem_id, user)
        return detail

    async def _require_solutions_enabled(self) -> None:
        if not await self._feature_enabled("solutions"):
            raise APIError(RESOURCE_STATE_CONFLICT, "题解功能未开放", 409)

    async def _require_comments_enabled(self) -> None:
        if not await self._feature_enabled("comments"):
            raise APIError(RESOURCE_STATE_CONFLICT, "评论功能未开放", 409)

    async def _require_codes_enabled(self) -> None:
        if not await self._feature_enabled("codes"):
            raise APIError(RESOURCE_STATE_CONFLICT, "代码广场功能未开放", 409)

    async def _author_briefs(
        self, user_ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, AuthorBrief]:
        rows = await self.users.get_briefs(list(dict.fromkeys(user_ids)))
        return {u.id: AuthorBrief.model_validate(u) for u in rows}
