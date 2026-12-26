"""Read-only bucket inventory bootstrap; resume at a durable catalog cursor.

Run after migration: python -m scripts.reconcile_resources --max-pages 10
Repeat until complete. This command cannot read object bodies or delete files.
"""

import argparse
import asyncio

from app.core.database import SessionLocal, engine
from app.services.storage_guard import reconcile_metadata_page


async def run(limit: int):
    try:
        for _ in range(limit):
            async with SessionLocal.begin() as db:
                page = await reconcile_metadata_page(db)
            print(f"processed={page['processed']} complete={page['complete']}")
            if page["complete"]:
                break
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-pages", type=int, choices=range(1, 101), default=1, metavar="1..100")
    asyncio.run(run(parser.parse_args().max_pages))
