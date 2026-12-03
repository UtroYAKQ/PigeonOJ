"""题目视图装配：摘要、样例、测试点回读。"""
from __future__ import annotations

import asyncio
import uuid

from app.models.problem import Problem, TestCase
from app.schemas.problem import ProblemSummary, SampleOut, TestCaseOut

from app.core.storage import get_storage
from app.services.problem.case_state import _CASE_FETCH_CONCURRENCY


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

        out: list[TestCaseOut] = []
        for tc in rows:
            input_text, expected_text = await asyncio.gather(
                _fetch(tc.input_oss_id), _fetch(tc.expected_output_oss_id)
            )
            out.append(TestCaseOut(
                id=str(tc.id),
                name=tc.name,
                sort_order=tc.sort_order,
                input=input_text,
                expected_output=expected_text,
                staged=staged,
            ))
        return out