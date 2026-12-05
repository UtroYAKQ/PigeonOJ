"""真实对象存储冒烟：默认跳过；本地 rustfs/MinIO 可用时用 STORAGE_SMOKE=1 执行。

CI 默认使用 FakeStorage 跑业务测试；本用例用于发布前验证真实 S3 兼容实现
（put / get / delete 往返），不进入常规测试门禁。
"""
from __future__ import annotations

import asyncio
import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("STORAGE_SMOKE") != "1",
    reason="set STORAGE_SMOKE=1 and start local MinIO/rustfs to run",
)


async def test_storage_roundtrip() -> None:
    from app.core.storage import get_storage

    storage = get_storage()
    key = f"tests/smoke/{uuid.uuid4().hex}"
    payload = b"pigeonoj-storage-smoke"
    stored = await storage.put_bytes(key, payload, "text/plain; charset=utf-8")
    try:
        data, content_type = await storage.get_bytes(stored.object_key)
        assert data == payload
        assert content_type.startswith("text/plain")
    finally:
        await asyncio.to_thread(
            storage.client.remove_object, storage.bucket, stored.object_key
        )