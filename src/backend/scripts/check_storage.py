"""Compose 启动时预检 S3，运行期间使用轻量 TCP + HTTP 探活。"""
import asyncio
import os
import socket
import sys
import urllib.request
from urllib.parse import urlsplit


async def wait_for_storage() -> None:
    from app.core.storage import get_storage

    storage = get_storage()
    for attempt in range(30):
        try:
            await storage.ensure_ready()
            return
        except OSError:
            if attempt == 29:
                raise
            await asyncio.sleep(2)


def health() -> None:
    # 健康检查进程不导入整个后端应用。
    endpoint = urlsplit("//" + os.environ["S3_ENDPOINT"])
    secure = os.getenv("S3_SECURE", os.getenv("MINIO_SECURE", "false")).lower()
    port = endpoint.port or (443 if secure in {"true", "1", "yes", "on"} else 80)
    for address in (("db", 5432), ("redis", 6379), (endpoint.hostname, port)):
        with socket.create_connection(address, timeout=2):
            pass
    with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=3):
        pass


if __name__ == "__main__":
    if "--health" in sys.argv:
        health()
    else:
        asyncio.run(wait_for_storage())
