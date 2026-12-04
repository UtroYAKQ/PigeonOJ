"""判题仓储：Judge 数据访问。"""
from __future__ import annotations
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.judge import Submission, SubmissionTestCaseResult
from app.schemas.judge import CaseResultRow


class JudgeRepository:
    async def write_case_results(
        self, db: AsyncSession, rows: list[CaseResultRow]
    ) -> None:
        """批量写入逐测试点结果：PG INSERT ... ON CONFLICT DO UPDATE 单次往返
        （重判场景命中 uq_submission_case 唯一约束转更新，幂等可重复应用）。"""
        if not rows:
            return
        stmt = pg_insert(SubmissionTestCaseResult).values(
            [row.model_dump() for row in rows]
        )
        stmt = stmt.on_conflict_do_update(
            constraint="uq_submission_case",
            set_={
                "status": stmt.excluded.status,
                "time_used_ms": stmt.excluded.time_used_ms,
                "memory_used_kb": stmt.excluded.memory_used_kb,
                "score": stmt.excluded.score,
                "output": stmt.excluded.output,
                "message": stmt.excluded.message,
            },
        )
        await db.execute(stmt)

    async def finish_submission(
        self, db: AsyncSession, submission: Submission, *, status: str, score: int,
        time_used_ms: int | None, memory_used_kb: int | None, error_message: str | None = None,
    ) -> None:
        submission.status = status
        submission.score = score
        submission.time_used_ms = time_used_ms
        submission.memory_used_kb = memory_used_kb
        submission.error_message = error_message
        await db.flush()
