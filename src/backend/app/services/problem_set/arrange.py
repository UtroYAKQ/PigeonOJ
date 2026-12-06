"""题单按页批量编排（统一保存）的应用逻辑。"""
from __future__ import annotations

import uuid

from app.core.exceptions import APIError, RESOURCE_DUPLICATE, RESOURCE_NOT_FOUND
from app.models.problem_set import ProblemSetItem
from app.repositories.problem_set import ProblemSetRepository
from app.schemas.problem_set import ProblemSetItemsArrange


async def apply_page_arrange(
    repo: ProblemSetRepository,
    *,
    set_id: uuid.UUID,
    ordered: list[uuid.UUID],
    body: ProblemSetItemsArrange,
    added_by: uuid.UUID,
) -> None:
    """按页应用批量编排（调用方已完成权限与候选可加入校验）。

    - removed：必须属于题单，否则 3001
    - appended：不得与现有题目重复（3003），统一追加到末尾
    - ordered：本页保留题目的最终顺序，按页起始位置原位落排，只影响本页
    """
    existing = set(ordered)
    removed = set(body.removed_problem_ids)
    if removed - existing:
        raise APIError(RESOURCE_NOT_FOUND, "题目不在该题单中", 404)
    if set(body.appended_problem_ids) & existing:
        raise APIError(RESOURCE_DUPLICATE, "题目在题单中重复", 409)

    await repo.delete_items(set_id, list(removed))
    final = [problem_id for problem_id in ordered if problem_id not in removed]

    page_ids: set[uuid.UUID] = set()
    if body.ordered_problem_ids:
        page_ids = set(body.ordered_problem_ids)
        if not page_ids <= (set(final) | set(body.appended_problem_ids)):
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该题单中", 404)
        rest = [problem_id for problem_id in final if problem_id not in page_ids]
        offset = min((body.page - 1) * body.page_size, len(rest))
        final = rest[:offset] + list(body.ordered_problem_ids) + rest[offset:]

    # 未出现在本页顺序里的新增题统一追加到末尾
    final.extend(
        problem_id
        for problem_id in body.appended_problem_ids
        if problem_id not in page_ids
    )
    await repo.create_items(
        [
            ProblemSetItem(
                problem_set_id=set_id,
                problem_id=problem_id,
                sort_order=0,
                added_by=added_by,
            )
            for problem_id in body.appended_problem_ids
        ]
    )
    await repo.set_item_orders(set_id, final)