"""存储维护入口：测试点历史修剪 + blob 孤儿回收。

用法（仓库根 .venv 解释器）：
    python -m scripts.storage_gc              # 试运行
    python -m scripts.storage_gc --apply      # 实际执行
    python -m scripts.storage_gc --retention-days 30 --skip-prune
"""
from __future__ import annotations

import argparse

import asyncio

from app.core.database import SessionLocal
from app.services.storage_maintenance import gc_blobs, prune_test_cases


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="实际执行删除")
    parser.add_argument("--retention-days", type=int, default=30)
    parser.add_argument("--skip-prune", action="store_true")
    args = parser.parse_args()

    if not args.skip_prune:
        async with SessionLocal() as db:
            pruned = await prune_test_cases(
                db, retention_days=args.retention_days, apply=args.apply
            )
            await db.commit()
        print(f"prune_test_cases: {pruned}")

    async with SessionLocal() as db:
        result = await gc_blobs(
            db, retention_days=args.retention_days, apply=args.apply
        )
    print(f"gc_blobs: {result}")


if __name__ == "__main__":
    asyncio.run(main())