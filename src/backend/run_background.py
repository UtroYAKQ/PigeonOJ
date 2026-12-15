"""独立网关或调度器，角色由 BACKEND_ROLE 指定。"""
import asyncio
import os
from pathlib import Path
import signal
import sys
import tempfile
import time


def heartbeat_file() -> Path:
    return Path(tempfile.gettempdir()) / ("pigeonoj-" + os.environ["BACKEND_ROLE"] + ".alive")


async def main() -> None:
    from app.core.init_app import runtime
    from app.settings.config import get_settings

    role = get_settings().backend_role
    if role not in ("gateway", "scheduler"):
        raise RuntimeError("请设置 BACKEND_ROLE=gateway 或 scheduler")
    stop = asyncio.Event()
    if os.name != "nt":
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop.set)
    heartbeat = heartbeat_file()
    try:
        async with runtime(role):
            while not stop.is_set():
                heartbeat.touch()
                try:
                    await asyncio.wait_for(stop.wait(), 5)
                except TimeoutError:
                    pass
    finally:
        heartbeat.unlink(missing_ok=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--health"]:
        path = heartbeat_file()
        sys.exit(0 if path.exists() and time.time() - path.stat().st_mtime < 20 else 1)
    asyncio.run(main())
