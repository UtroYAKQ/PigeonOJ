"""对象存储维护：内容寻址 blob 的引用扫描、测试点历史修剪与孤儿回收。

对象不再由业务直接删除（共享 blob 可能被多处引用），统一由本模块按 DB 引用判定：
- 结构化引用：spj / test_cases / avatar_url 等字段；
- 文本引用：题面、题解、广场、评论、比赛公告、站点配置等 Markdown 中的站内图片 URL；
- 测试点历史版本：超过保留期且不在生效/暂存集、也无判题结果引用时删除行，
  其对象随后因无引用被回收。
"""
from __future__ import annotations

import asyncio
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import unquote

from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import get_storage, normalize_key
from app.models.problem import Problem, TestCase

logger = logging.getLogger(__name__)

_BLOB_RE = re.compile(r"blobs/(?:public|private)/[0-9a-f]{64}")
_BLOB_PREFIX = "blobs/"
_CANONICAL_BLOB = re.compile(r"blobs/(public|private|inbox)/[0-9a-f]{64}")
_CANONICAL_THUMB = re.compile(r"(blobs/public/[0-9a-f]{64})@w(?:96|192|384|640|960|1280)\.webp")


def managed_blob_kind_and_base(key: str) -> tuple[str, str]:
    """Only canonical content-addressed objects and known thumbnail sizes."""
    if match := _CANONICAL_BLOB.fullmatch(key):
        return match.group(1), key
    if match := _CANONICAL_THUMB.fullmatch(key):
        return "thumbnail", match.group(1)
    return "other", key

# 可能内嵌站内图片的文本列（Markdown / JSON）；新增内容字段后需同步补充。
_TEXT_COLUMNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "problems",
        (
            "description",
            "input_description",
            "output_description",
            "note",
            "background",
            "solution",
            "samples",
        ),
    ),
    ("solutions", ("content",)),
    ("plaza_posts", ("description",)),
    ("comments", ("content",)),
    ("contests", ("description", "announcement", "logo")),
    ("organizations", ("description",)),
    ("teams", ("description",)),
    ("problem_sets", ("description",)),
    ("problem_verifications", ("comment",)),
    ("system_configs", ("config_value",)),
    ("users", ("signature",)),
    ("homeworks", ("instructions",)),
    ("system_events", ("content",)),
)


def extract_blob_keys(value: Any) -> set[str]:
    """从任意文本 / JSON 值中提取站内 blob key。"""
    if value is None:
        return set()
    if not isinstance(value, str):
        value = str(value)
    keys = set(_BLOB_RE.findall(value))
    # Browsers decode URL-encoded path components before sending them. Be
    # conservative about links in stored Markdown/JSON too.
    if "%" in value:
        keys.update(_BLOB_RE.findall(unquote(value)))
    return keys


def _add_reference(refs: set[str], value: str | None) -> None:
    if not value:
        return
    key = normalize_key(value)
    if key.startswith(_BLOB_PREFIX):
        refs.add(key.split("@w", 1)[0])


async def scan_referenced_keys(db: AsyncSession, *, strict: bool = False) -> set[str]:
    """收集当前仍被数据库引用的全部 blob key（本文不包含缩略图派生 key）。"""
    refs: set[str] = set()

    for row in (
        await db.execute(text("SELECT spj_oss_id, pending_spj_oss_id FROM problems"))
    ).all():
        _add_reference(refs, row[0])
        _add_reference(refs, row[1])

    for row in (
        await db.execute(
            text("SELECT input_oss_id, expected_output_oss_id FROM test_cases")
        )
    ).all():
        _add_reference(refs, row[0])
        _add_reference(refs, row[1])

    for row in (await db.execute(text(
        "SELECT sqlite_standards, pending_sqlite_standards FROM problems WHERE sqlite_standards IS NOT NULL OR pending_sqlite_standards IS NOT NULL"
    ))).all():
        for standards in row:
            for item in (standards or {}).values():
                _add_reference(refs, item["key"])

    # Do not treat user-provided Markdown as a private attachment reference.
    for key in await db.scalars(
        text("SELECT DISTINCT jsonb_array_elements_text(image_keys) FROM messages WHERE image_keys <> '[]'::jsonb")
    ):
        _add_reference(refs, key)

    for table in ("users", "organizations", "teams"):
        for row in (await db.execute(text(f"SELECT avatar_url FROM {table}"))).all():
            _add_reference(refs, row[0])

    for value in await db.scalars(text(
        "SELECT content FROM messages WHERE content LIKE '%blobs/public/%'"
    )):
        refs.update(key for key in extract_blob_keys(value) if key.startswith("blobs/public/"))

    for table, columns in _TEXT_COLUMNS:
        for column in columns:
            try:
                rows = await db.execute(
                    text(
                        f"SELECT {column}::text FROM {table} "
                        f"WHERE {column} IS NOT NULL "
                        f"AND {column}::text LIKE '%blobs/%'"
                    )
                )
            except Exception:  # noqa: BLE001 —— 列缺失 / 类型差异不应中断整轮 GC
                if strict:
                    raise
                await db.rollback()
                logger.warning("storage gc 跳过 %s.%s", table, column)
                continue
            for (value,) in rows.all():
                refs.update(extract_blob_keys(value))
    return refs


async def prune_test_cases(
    db: AsyncSession, *, retention_days: int = 30, apply: bool = False
) -> int:
    """删除超过保留期、已不在目标集、且无判题结果引用的历史测试点行。"""
    if retention_days < 0:
        raise ValueError("retention_days 不能为负")
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)

    result_ids = {
        row[0]
        for row in (
            await db.execute(
                text(
                    "SELECT DISTINCT test_case_id FROM submission_test_case_results "
                    "WHERE test_case_id IS NOT NULL"
                )
            )
        ).all()
    }
    problems = (await db.execute(select(Problem))).scalars().all()
    cases = (await db.execute(select(TestCase))).scalars().all()
    by_problem: dict[uuid.UUID, list[TestCase]] = {}
    for case in cases:
        by_problem.setdefault(case.problem_id, []).append(case)

    deletable: list[TestCase] = []
    for problem in problems:
        keep = {str(cid) for cid in (problem.active_case_ids or [])}
        keep.update(str(cid) for cid in (problem.pending_case_ids or []))
        for case in by_problem.get(problem.id, []):
            if str(case.id) in keep:
                continue
            if case.id in result_ids:
                continue
            if case.updated_at >= cutoff:
                continue
            deletable.append(case)

    if not deletable:
        return 0
    if not apply:
        return len(deletable)

    ids = [case.id for case in deletable]
    # origin_id 仅用于版本溯源；删除旧版本前先断开新行对其引用。
    await db.execute(
        update(TestCase).where(TestCase.origin_id.in_(ids)).values(origin_id=None)
    )
    await db.execute(delete(TestCase).where(TestCase.id.in_(ids)))
    return len(ids)


async def gc_blobs(
    db: AsyncSession, *, retention_days: int = 30, apply: bool = False
) -> dict[str, int]:
    """回收无 DB 引用且超过保留期的 blob（含其缩略图派生对象）。"""
    if retention_days < 0:
        raise ValueError("retention_days 不能为负")
    refs = await scan_referenced_keys(db, strict=True)
    try:
        storage = get_storage()
    except OSError:
        logger.warning("对象存储未配置，跳过 blob GC")
        return {"referenced": len(refs), "scanned": 0, "deleted": 0}

    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    objects = await asyncio.to_thread(storage.list_blobs)
    candidates: list[str] = []
    for name, last_modified in objects:
        kind, base = managed_blob_kind_and_base(name)
        if kind == "other" or base in refs:
            continue
        if last_modified is not None:
            if last_modified.tzinfo is None:
                last_modified = last_modified.replace(tzinfo=timezone.utc)
            if last_modified >= cutoff:
                continue
        candidates.append(name)

    if not apply or not candidates:
        return {
            "referenced": len(refs),
            "scanned": len(objects),
            "candidates": len(candidates),
            "deleted": 0,
        }
    # A late reference created while S3 was being listed must be kept.
    current_refs = await scan_referenced_keys(db, strict=True)
    candidates = [key for key in candidates if key.split("@w", 1)[0] not in current_refs]
    deleted = await asyncio.to_thread(storage.remove_blobs, candidates) if candidates else 0
    return {
        "referenced": len(refs),
        "scanned": len(objects),
        "candidates": len(candidates),
        "deleted": deleted,
    }


async def storage_maintenance_loop(
    interval_seconds: int = 6 * 3600, retention_days: int = 30
) -> None:
    """周期性执行测试点历史修剪 + blob 孤儿回收；单轮失败不影响后续轮次。"""
    from app.core.database import SessionLocal

    first_round = True
    while True:
        try:
            if first_round:
                await asyncio.sleep(60)
                first_round = False
            async with SessionLocal() as db:
                pruned = await prune_test_cases(
                    db, retention_days=retention_days, apply=True
                )
                await db.commit()
            async with SessionLocal() as db:
                result = await gc_blobs(
                    db, retention_days=retention_days, apply=True
                )
            if pruned or result["deleted"]:
                logger.info(
                    "storage gc: pruned_cases=%d deleted_blobs=%d referenced=%d",
                    pruned,
                    result["deleted"],
                    result["referenced"],
                )
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 单轮失败不影响后续轮次
            logger.exception("对象存储维护循环异常")
        await asyncio.sleep(interval_seconds)


__all__ = [
    "extract_blob_keys",
    "gc_blobs",
    "prune_test_cases",
    "scan_referenced_keys",
    "storage_maintenance_loop",
]