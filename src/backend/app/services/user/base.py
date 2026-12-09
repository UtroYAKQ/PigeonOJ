from __future__ import annotations
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.enums import UserStatus
from app.repositories.role import RoleRepository
from app.repositories.session import SessionRepository
from app.repositories.user import UserRepository
from app.repositories.follow import UserFollowRepository
from app.core.exceptions import (
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
    APIError,
)
from app.core.dependency import invalidate_user_snapshot
from app.services.ports import ProblemDetailPort
from app.services.user.constants import logger


class UserBase:
    def __init__(
        self,
        db: AsyncSession,
        *,
        problem_detail: ProblemDetailPort | None = None,
    ) -> None:
        self.db = db
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)
        self.roles = RoleRepository(db)
        self.follows = UserFollowRepository(db)
        self._problem_detail = problem_detail

    def _require_problem_detail(self) -> ProblemDetailPort:
        if self._problem_detail is None:
            raise RuntimeError("UserService 未装配 ProblemDetailPort（请经 deps Provider 构造）")
        return self._problem_detail

    async def _set_status(self, user_id: uuid.UUID, status: UserStatus, action_label: str) -> None:
        target = await self.users.get_by_id(user_id)
        if target is None:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)
        if target.status == UserStatus.DELETED:
            raise APIError(RESOURCE_STATE_CONFLICT, f"已注销账号不可{action_label}", 409)
        target.status = status
        await self.db.flush()
        await invalidate_user_snapshot(user_id)
        logger.info("admin %s user=%s -> %s", action_label, user_id, status)
