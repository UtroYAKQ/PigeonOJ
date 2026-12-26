"""Backfill missing resource edges in small transactions. Safe to interrupt and resume."""

import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal, engine
from app.services.storage_backfill import add_configured_origins, backfill_reference_page
from app.settings.config import get_settings


async def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument(
        "--add-configured-origins",
        action="store_true",
        help="add explicitly configured owned origins and rebuild references",
    )
    options = args.parse_args()
    try:
        if options.add_configured_origins:
            async with SessionLocal.begin() as db:
                await add_configured_origins(db, get_settings().storage_public_origins)
        while True:
            async with SessionLocal.begin() as db:
                done = await backfill_reference_page(db)
            if done:
                return
            await asyncio.sleep(0.025)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
