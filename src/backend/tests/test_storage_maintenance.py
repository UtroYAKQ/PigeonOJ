"""Content-addressed storage I/O and upstream error handling."""
from __future__ import annotations

from unittest.mock import Mock

from botocore.exceptions import ClientError

import pytest


async def test_put_bytes_content_addressed_dedup() -> None:
    from app.core.storage import S3Storage

    storage = S3Storage()
    storage._client = client = Mock()
    client.put_object.return_value = {"ETag": '"fake"'}
    client.head_object.side_effect = [
        ClientError({"Error": {"Code": "404"}}, "HeadObject"),
        {"ContentType": "image/png", "ContentLength": 10, "ETag": '"fake"'},
        {"ContentType": "image/png", "ContentLength": 10, "ETag": '"fake"'},
    ]
    first = await storage.put_bytes("users/1/avatar/a", b"same-bytes", "image/png")
    second = await storage.put_bytes("users/2/avatar/b", b"same-bytes", "image/png")

    assert first.object_key.startswith("blobs/public/")
    assert first.object_key == second.object_key
    client.head_bucket.assert_called_once()
    client.put_object.assert_called_once_with(
        Bucket=storage.bucket, Key=first.object_key, Body=b"same-bytes", ContentType="image/png"
    )


async def test_permission_denied_is_not_a_miss() -> None:
    from app.core.storage import S3Storage

    storage = S3Storage()
    storage._client = client = Mock()
    denied = ClientError({"Error": {"Code": "403"}}, "HeadBucket")
    client.head_bucket.side_effect = denied
    with pytest.raises(OSError):
        await storage.put_bytes("a", b"x", "text/plain")
    client.create_bucket.assert_not_called()
    client.head_bucket.side_effect = None
    client.head_object.side_effect = denied
    with pytest.raises(OSError):
        await storage.put_bytes("a", b"x", "text/plain")
    client.put_object.assert_not_called()
