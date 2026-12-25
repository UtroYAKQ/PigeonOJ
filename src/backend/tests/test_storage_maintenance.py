"""存储维护测试：内容寻址去重、孤儿回收、测试点历史修剪。"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from botocore.exceptions import ClientError

import pytest
from sqlalchemy import delete, select

from app.core.database import SessionLocal
from app.models.problem import Problem, TestCase
from app.models.user import User
from app.services import storage_maintenance as maintenance
from app.services.storage_maintenance import extract_blob_keys


@pytest.mark.no_db
def test_extract_blob_keys() -> None:
    digest = "a" * 64
    assert extract_blob_keys(f"x ![图](blobs/public/{digest}) y") == {
        f"blobs/public/{digest}"
    }
    assert extract_blob_keys("no blob here") == set()
    assert extract_blob_keys(f"![encoded](/api/v1/files/blobs%2Fpublic%2F{digest}?w=96)") == {f"blobs/public/{digest}"}


@pytest.mark.no_db
async def test_put_bytes_content_addressed_dedup() -> None:
    from app.core.storage import S3Storage

    storage = S3Storage()
    storage._client = client = Mock()
    client.head_object.side_effect = [
        ClientError({"Error": {"Code": "404"}}, "HeadObject"),
        {"ContentType": "image/png", "ContentLength": 10},
    ]
    first = await storage.put_bytes("users/1/avatar/a", b"same-bytes", "image/png")
    second = await storage.put_bytes("users/2/avatar/b", b"same-bytes", "image/png")

    assert first.object_key.startswith("blobs/public/")
    assert first.object_key == second.object_key
    client.head_bucket.assert_called_once()
    client.put_object.assert_called_once_with(
        Bucket=storage.bucket, Key=first.object_key, Body=b"same-bytes", ContentType="image/png"
    )


@pytest.mark.no_db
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


@pytest.mark.no_db
def test_gc_pagination_and_partial_delete() -> None:
    from app.core.storage import S3Storage

    storage = S3Storage()
    storage._client = client = Mock()
    now = datetime.now(timezone.utc)
    client.get_paginator.return_value.paginate.return_value = [
        {"Contents": [{"Key": "blobs/a", "LastModified": now}]},
        {"Contents": [{"Key": "blobs/b", "LastModified": now}]},
    ]
    assert storage.list_blobs() == [("blobs/a", now), ("blobs/b", now)]
    client.get_paginator.return_value.paginate.assert_called_once_with(Bucket=storage.bucket, Prefix="blobs/")
    client.delete_objects.return_value = {
        "Deleted": [{"Key": "blobs/a"}], "Errors": [{"Key": "blobs/b", "Code": "AccessDenied"}]
    }
    assert storage.remove_blobs(["blobs/a", "blobs/b"]) == 1
    with pytest.raises(ValueError):
        storage.remove_blobs(["foreign/a"])


@pytest.mark.no_db
async def test_gc_blobs_keeps_referenced_and_deletes_orphan(monkeypatch) -> None:
    old = datetime.now(timezone.utc) - timedelta(days=40)
    new = datetime.now(timezone.utc) - timedelta(days=1)

    keep = "blobs/public/" + "a" * 64
    orphan = "blobs/public/" + "b" * 64
    fresh = "blobs/public/" + "c" * 64

    class FakeStorage:
        def list_blobs(self):
            return [
                (keep, old), (orphan, old),
                (orphan + "@w96.webp", old), (fresh, new),
                ("blobs/legacy-object", old),
            ]

        def remove_blobs(self, keys):
            assert keys == [orphan, orphan + "@w96.webp"]
            return len(keys)

    async def fake_scan(db, *, strict=False):
        assert strict
        return {keep}

    monkeypatch.setattr(maintenance, "scan_referenced_keys", fake_scan)
    monkeypatch.setattr(maintenance, "get_storage", lambda: FakeStorage())

    result = await maintenance.gc_blobs(None, retention_days=30, apply=True)
    assert result["referenced"] == 1
    assert result["deleted"] == 2


async def test_prune_test_cases_keeps_active_and_removes_old() -> None:
    async with SessionLocal() as db:
        admin = (
            await db.execute(
                select(User).where(User.email == "admin@pigeonoj.dev")
            )
        ).scalar_one()
        problem = Problem(
            title=f"存储维护测试 {uuid.uuid4().hex}",
            description="D",
            owner_id=admin.id,
            status="published",
            visibility="public",
            verified_at=datetime.now(timezone.utc),
        )
        db.add(problem)
        await db.flush()
        keep = TestCase(
            problem_id=problem.id,
            input_oss_id="blobs/private/keep-in",
            expected_output_oss_id="blobs/private/keep-out",
        )
        old = TestCase(
            problem_id=problem.id,
            input_oss_id="blobs/private/old-in",
            expected_output_oss_id="blobs/private/old-out",
            updated_at=datetime.now(timezone.utc) - timedelta(days=40),
        )
        db.add_all([keep, old])
        await db.flush()
        problem.active_case_ids = [str(keep.id)]
        await db.commit()

        pruned = await maintenance.prune_test_cases(
            db, retention_days=30, apply=True
        )
        await db.commit()

        remaining = (
            await db.execute(select(TestCase).where(TestCase.problem_id == problem.id))
        ).scalars().all()
        assert pruned == 1
        assert [row.id for row in remaining] == [keep.id]

        await db.execute(delete(TestCase).where(TestCase.problem_id == problem.id))
        await db.delete(problem)
        await db.commit()