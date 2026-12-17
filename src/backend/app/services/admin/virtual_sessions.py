"""Platform admin read model for virtual sessions (no participant impersonation)."""
from __future__ import annotations

from uuid import UUID

from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.enums import ContestStatus, ContestType
from app.repositories.admin_virtual import AdminVirtualRepository
from app.schemas.admin import AdminVirtualSessionDetail, AdminVirtualSessionItem
from app.utils.datetime import utcnow


class AdminVirtualSessionService:
    def __init__(self, repository: AdminVirtualRepository) -> None:
        self.repository = repository

    async def list_sessions(
        self,
        *,
        page: int,
        page_size: int,
        title: str | None,
        team: str | None,
        creator: str | None,
        source: ContestType | None,
        status: ContestStatus | None,
    ) -> tuple[list[AdminVirtualSessionItem], int]:
        rows, total = await self.repository.list_sessions(
            utcnow(),
            page=page,
            page_size=page_size,
            title=(title or "").strip(),
            team=(team or "").strip(),
            creator=(creator or "").strip(),
            source=source,
            status=status,
        )
        return [AdminVirtualSessionItem.model_validate(row) for row in rows], total

    async def get_session(self, session_id: UUID) -> AdminVirtualSessionDetail:
        row = await self.repository.get_session(session_id, utcnow())
        if row is None:
            raise APIError(RESOURCE_NOT_FOUND, "虚拟场次不存在", 404)
        return AdminVirtualSessionDetail.model_validate(row)
