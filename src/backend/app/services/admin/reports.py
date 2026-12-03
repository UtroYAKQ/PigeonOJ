"""举报处理：列表、详情、内容摘要回填与处置。"""
from __future__ import annotations
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.enums import ReportStatus
from app.models.user import User
from app.repositories.admin import ReportRepository
from app.repositories.community import (
    CodeShareRepository,
    CommentRepository,
    SolutionRepository,
)
from app.repositories.problem import ProblemRepository
from app.repositories.user import UserRepository
from app.schemas.admin import (
    ReportOut,
)
from app.utils.datetime import utcnow
from app.utils.pagination import PaginatedResponse
from app.core.exceptions import (
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
    APIError,
)

class ReportService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = ReportRepository(db)
        # 举报内容摘要回填所需的邻域聚合仓储（构造期一次性装配，方法体不自构）
        self.users = UserRepository(db)
        self.solutions = SolutionRepository(db)
        self.code_shares = CodeShareRepository(db)
        self.comments = CommentRepository(db)
        self.problems = ProblemRepository(db)

    async def list(self, page: int, page_size: int, status: str | None) -> PaginatedResponse[ReportOut]:
        rows, total = await self.repo.list_page(page, page_size, status)
        reporter_ids = {r.reporter_id for r in rows}
        nicknames = await self.users.get_nicknames(list(reporter_ids))
        summaries = await self._target_summaries(rows)
        items = [self._to_out(row, nicknames, summaries) for row in rows]
        return PaginatedResponse[ReportOut](items=items, total=total, page=page, page_size=page_size)

    async def get(self, report_id: uuid.UUID) -> ReportOut:
        """单条举报详情（举报详情页按 id 直接打开，无需先经列表）。"""
        report = await self.repo.get_by_id(report_id)
        if report is None:
            raise APIError(RESOURCE_NOT_FOUND, "举报不存在", 404)
        nicknames = await self.users.get_nicknames([report.reporter_id])
        summaries = await self._target_summaries([report])
        return self._to_out(report, nicknames, summaries)

    def _to_out(
        self,
        row,
        nicknames: dict[uuid.UUID, str],
        summaries: dict[uuid.UUID, str],
    ) -> ReportOut:
        return ReportOut(
            id=str(row.id),
            target_type=row.target_type,
            target_id=str(row.target_id),
            target_summary=summaries.get(row.target_id),
            reporter_nickname=nicknames.get(row.reporter_id, "未知用户"),
            reason=row.reason,
            status=row.status,
            handled_by=str(row.handled_by) if row.handled_by else None,
            handled_at=row.handled_at.isoformat() if row.handled_at else None,
            created_at=row.created_at.isoformat(),
        )

    async def _target_summaries(self, rows: list) -> dict[uuid.UUID, str]:
        """回填被举报内容摘要（题解标题 / 代码分享标题 / 评论正文截断 / 题目标题；community.md）。"""
        solution_ids = [r.target_id for r in rows if r.target_type == "solution"]
        code_share_ids = [r.target_id for r in rows if r.target_type == "code_share"]
        comment_ids = [r.target_id for r in rows if r.target_type == "comment"]
        problem_ids = [r.target_id for r in rows if r.target_type == "problem"]
        summaries: dict[uuid.UUID, str] = {}
        for row in await self.solutions.get_by_ids(list(dict.fromkeys(solution_ids))):
            summaries[row.id] = row.title[:100]
        for row in await self.code_shares.get_by_ids(
            list(dict.fromkeys(code_share_ids))
        ):
            summaries[row.id] = row.title[:100]
        for row in await self.comments.get_by_ids(list(dict.fromkeys(comment_ids))):
            summaries[row.id] = row.content[:100]
        for pid, title in (await self.problems.get_titles(list(dict.fromkeys(problem_ids)))).items():
            summaries[pid] = title[:100]
        return summaries

    async def handle(self, report_id: uuid.UUID, admin: User, action: str) -> None:
        """处理举报：handled（通过）/ ignored（驳回），见 docs/contracts.md §11。"""
        report = await self.repo.get_by_id(report_id)
        if report is None:
            raise APIError(RESOURCE_NOT_FOUND, "举报不存在", 404)
        if report.status != ReportStatus.PENDING:
            raise APIError(RESOURCE_STATE_CONFLICT, "该举报已处理", 409)
        report.status = action
        report.handled_by = admin.id
        report.handled_at = utcnow()
        await self.db.flush()
