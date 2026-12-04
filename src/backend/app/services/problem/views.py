"""题目视图装配：摘要、样例、测试点回读。"""
from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

from app.models.problem import Problem, TestCase
from app.schemas.problem import ProblemSummary, SampleOut, TagPublic, TestCaseOut

from app.core.storage import get_storage
from app.services.problem.case_state import _CASE_FETCH_CONCURRENCY
from app.services.problem.verification_rules import needs_reverification


class ProblemViewCases:
    async def _to_summary(self, problem: Problem, *, with_tags: bool = True) -> ProblemSummary:
        """题目写操作统一返回装配：摘要 + 通过率计数 + 标签。"""
        summary = ProblemSummary.model_validate(problem)
        await self.attach_counters([summary])
        if with_tags:
            await self.attach_tags([summary])
        return summary

    @staticmethod
    def _samples_view(problem: Problem) -> list[SampleOut]:
        """problems.samples JSONB → 展示结构（name 按序派生，不暴露内部 id）。"""
        return [
            SampleOut(
                name=f"sample{index}",
                input=item.get("input") or "",
                output=item.get("output") or "",
                explanation=item.get("explanation") or "",
            )
            for index, item in enumerate(problem.samples or [], start=1)
            if isinstance(item, dict)
        ]

    async def _cases_out(
        self, problem_id: uuid.UUID, rows: list[TestCase], *, staged: bool,
    ) -> list[TestCaseOut]:
        """回读测试点内容；对象存储往返并发化（每测试点 2 次，串行随点数线性恶化）。"""
        storage = get_storage()
        sem = asyncio.Semaphore(_CASE_FETCH_CONCURRENCY)

        async def _fetch(oss_id: str | None) -> str | None:
            if not oss_id:
                return None
            async with sem:
                raw, _ = await storage.get_bytes(oss_id)
            return raw.decode("utf-8", errors="replace")

        async def _fetch_row(tc: TestCase) -> TestCaseOut:
            input_text, expected_text = await asyncio.gather(
                _fetch(tc.input_oss_id), _fetch(tc.expected_output_oss_id)
            )
            return TestCaseOut(
                id=str(tc.id),
                name=tc.name,
                sort_order=tc.sort_order,
                input=input_text,
                expected_output=expected_text,
                staged=staged,
            )

        # 跨测试点并发：信号量限制总文件读取数，避免逐行串行累加存储 RTT
        return list(await asyncio.gather(*(_fetch_row(tc) for tc in rows)))

    async def verification_flags(self, problem_ids: list[uuid.UUID]) -> dict[uuid.UUID, bool]:
        """返回 {problem_id: needs_reverification} 用于 scope=mine 列表。

        精确判定：存在暂存改动（pending 非NULL）或样例晚于最近验题通过时间。
        """
        if not problem_ids:
            return {}
        rows = await self.problems.verification_snapshot_fields(problem_ids)
        flags: dict[uuid.UUID, bool] = {}
        for row in rows:
            snapshot = SimpleNamespace(
                verified_at=row.verified_at,
                samples_updated_at=row.samples_updated_at,
                pending_case_ids=row.pending_case_ids,
                pending_spj_oss_id=row.pending_spj_oss_id,
            )
            flags[row.id] = needs_reverification(snapshot)
        return flags

    async def attach_counters(self, summaries: list) -> None:
        """按 id 批量回填通过率计数到 ProblemSummary（无计数行保持 0；API 层调用）。"""
        ids = {item.id for item in summaries}
        if not ids:
            return
        counters = await self.problems.counters_for(list(ids))
        for item in summaries:
            counter = counters.get(item.id)
            if counter is not None:
                item.submission_count = counter.submission_count
                item.accepted_count = counter.accepted_count

    async def attach_solve_status(self, summaries: list, viewer: object | None) -> None:
        """按 viewer 批量回填题库列表作答状态（未提交过的题保持 None=未提交过；API 层调用）。"""
        viewer_id = getattr(viewer, "id", None)
        if viewer_id is None or not summaries:
            return
        status_map = await self.problems.solve_status_map(
            viewer_id, [item.id for item in summaries]
        )
        for item in summaries:
            if item.id in status_map:
                item.solved = status_map[item.id]

    async def attach_tags(self, summaries: list) -> None:
        """按 id 批量回填标签（含 color）到 ProblemSummary；API 层调用。"""
        ids = {item.id for item in summaries}
        if not ids:
            return
        tags_map = await self.tags.tags_for_problems(list(ids))
        for item in summaries:
            tags = tags_map.get(item.id, [])
            item.tags = [TagPublic.model_validate(t) for t in tags]
