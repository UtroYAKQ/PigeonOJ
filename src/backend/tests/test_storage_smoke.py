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


@pytest.mark.no_db
async def test_storage_roundtrip() -> None:
    from app.core.storage import get_storage

    storage = get_storage()
    assert storage.bucket.endswith("-smoke"), "请设置专用 S3_BUCKET，名称以 -smoke 结尾"
    await storage.ensure_ready()
    payload = uuid.uuid4().bytes
    stored = await storage.put_bytes("problems/smoke", payload, "application/octet-stream")
    key = stored.object_key
    thumb = key + "@w96.webp"
    try:
        assert key.startswith("blobs/private/")
        assert await storage.put_bytes("problems/other", payload, "text/plain") == stored
        await storage.delete(key)
        assert await storage.get_bytes(key) == (payload, stored.content_type)
        assert b"".join([part async for part in storage.iter_object(key, 3)]) == payload
        await storage.put_derived(thumb, payload, "image/webp")
        assert {key, thumb} <= dict(await asyncio.to_thread(storage.list_blobs)).keys()
    finally:
        assert await asyncio.to_thread(storage.remove_blobs, [key, thumb]) == 2
    with pytest.raises(OSError):
        await storage.get_bytes(key)
