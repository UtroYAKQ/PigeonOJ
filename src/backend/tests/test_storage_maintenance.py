"""存储维护测试：内容寻址去重、孤儿回收、测试点历史修剪。"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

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


@pytest.mark.no_db
async def test_put_bytes_content_addressed_dedup() -> None:
    from app.core.storage import MinioStorage

    class FakeClient:
        def __init__(self) -> None:
            self.objects: dict[str, tuple[bytes, str]] = {}
            self.puts = 0

        def bucket_exists(self, bucket: str) -> bool:
            return True

        def make_bucket(self, bucket: str) -> None:
            pass

        def stat_object(self, bucket: str, key: str):
            if key not in self.objects:
                return None
            content, content_type = self.objects[key]
            return SimpleNamespace(content_type=content_type, size=len(content))

        def put_object(self, bucket, key, data, size, content_type):
            self.puts += 1
            self.objects[key] = (data.read(), content_type)

    storage = MinioStorage.__new__(MinioStorage)
    storage.bucket = "bucket"
    storage._bucket_ready = True
    storage.client = FakeClient()

    first = await storage.put_bytes("users/1/avatar/a", b"same-bytes", "image/png")
    second = await storage.put_bytes("users/2/avatar/b", b"same-bytes", "image/png")

    assert first.object_key.startswith("blobs/public/")
    assert first.object_key == second.object_key
    assert storage.client.puts == 1


@pytest.mark.no_db
async def test_gc_blobs_keeps_referenced_and_deletes_orphan(monkeypatch) -> None:
    old = datetime.now(timezone.utc) - timedelta(days=40)
    new = datetime.now(timezone.utc) - timedelta(days=1)

    class FakeClient:
        def list_objects(self, bucket, prefix, recursive):
            yield SimpleNamespace(object_name="blobs/public/keep", last_modified=old)
            yield SimpleNamespace(object_name="blobs/public/orphan", last_modified=old)
            yield SimpleNamespace(
                object_name="blobs/public/orphan@w96.webp", last_modified=old
            )
            yield SimpleNamespace(object_name="blobs/public/fresh", last_modified=new)

        def remove_objects(self, bucket, delete_objects):
            return []

    class FakeStorage:
        bucket = "bucket"
        client = FakeClient()

    async def fake_scan(db):
        return {"blobs/public/keep"}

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