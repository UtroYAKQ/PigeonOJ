"""Read-only admin inventory and bounded, permission-checked previews."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.storage import ObjectMetadata, S3Storage
from app.models.problem import Problem, TestCase as ProblemTestCase
from app.models.user import User
from app.services.admin import resources

OLD = datetime.now(UTC) - timedelta(days=45)
NEW = datetime.now(UTC) - timedelta(days=2)
PUBLIC = "blobs/public/" + "a" * 64
THUMB = PUBLIC + "@w96.webp"
JUDGE = "blobs/private/" + "b" * 64
FRESH = "blobs/public/" + "c" * 64
INBOX = "blobs/inbox/" + "d" * 64
LEGACY = "problems/old/test.in"


class InventoryStorage:
    def __init__(self):
        self.objects = [
            ObjectMetadata(PUBLIC, 300, OLD),
            ObjectMetadata(THUMB, 100, OLD),
            ObjectMetadata(JUDGE, 1000, OLD),
            ObjectMetadata(FRESH, 42, NEW),
            ObjectMetadata(INBOX, 500, OLD),
            ObjectMetadata(LEGACY, 32, OLD),
        ]
        self.scans = 0
        self.reads = []
        self.chunks = 0
        self.closed = False
        self.content = b"1 2\n"
    def list_resource_metadata(self):
        self.scans += 1
        return list(self.objects)
    async def iter_object(self, key, chunk_size):
        self.reads.append(key)
        try:
            for start in range(0, len(self.content), chunk_size):
                self.chunks += 1
                yield self.content[start:start + chunk_size]
        finally:
            self.closed = True


@pytest.fixture
def inventory(monkeypatch):
    storage = InventoryStorage()
    monkeypatch.setattr(resources, "get_storage", lambda: storage)
    return storage


async def _problem_with_reference(key: str, *, judge=False):
    async with SessionLocal() as db:
        admin = (await db.scalars(select(User).where(User.email == "admin@pigeonoj.dev"))).one()
        problem = Problem(title="Inventory test", description=f"![test](/api/v1/files/{key})" if not judge else "Statement",
                          owner_id=admin.id, visibility="private", status="draft")
        db.add(problem)
        await db.flush()
        if judge:
            case = ProblemTestCase(problem_id=problem.id, input_oss_id=key)
            db.add(case)
            await db.flush()
            problem.active_case_ids = [str(case.id)]
        await db.commit()
        return problem.id


async def test_inventory_admin_only_and_cache(client, admin_headers, user_headers, inventory):
    await _problem_with_reference(PUBLIC)
    url = "/api/v1/admin/resources"
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url, headers=user_headers)).status_code == 403
    assert (await client.get(url + "/preview", headers=user_headers, params={"object_key": JUDGE})).status_code == 403
    assert (await client.post(url + "/cleanup/preview", headers=admin_headers)).status_code == 404
    assert (await client.post(url + "/cleanup", headers=admin_headers)).status_code == 404
    assert inventory.scans == 0
    result = (await client.get(url, headers=admin_headers)).json()["data"]
    assert result["summary"] == {"count": 6, "bytes": 1974, "referenced_count": 2, "unreferenced_count": 3}
    status = {row["object_key"]: row["status"] for row in result["items"]}
    assert status == {PUBLIC: "referenced", THUMB: "referenced", JUDGE: "unreferenced",
                      FRESH: "unreferenced", INBOX: "unreferenced", LEGACY: "unknown"}
    assert result["scan_complete"]
    assert not any("url" in row for row in result["items"])
    page = (await client.get(url + "?kind=private&page_size=1", headers=admin_headers)).json()["data"]
    assert page["total"] == 1 and page["items"][0]["object_key"] == JUDGE
    assert inventory.scans == 1


async def test_preview_protects_inbox_and_unreferenced_and_bounds_reads(client, admin_headers, inventory):
    url = "/api/v1/admin/resources/preview"
    for key in (INBOX, LEGACY, PUBLIC, JUDGE):
        assert (await client.get(url, headers=admin_headers, params={"object_key": key})).status_code == 404
    assert inventory.reads == []
    problem_id = await _problem_with_reference(JUDGE, judge=True)
    inventory.content = b"a" * (1024 * 1024)
    response = await client.get(url, headers=admin_headers, params={"object_key": JUDGE})
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    data = response.json()["data"]
    assert data["truncated"] and len(data["content"]) == 64 * 1024
    assert data["problem_title"] == "Inventory test"
    assert inventory.chunks == 5 and inventory.closed
    async with SessionLocal() as db:
        problem = await db.get(Problem, problem_id)
        problem.active_case_ids = []
        await db.commit()
    assert (await client.get(url, headers=admin_headers, params={"object_key": JUDGE})).status_code == 404
    assert inventory.reads == [JUDGE]


async def test_binary_preview_and_incomplete_scan(client, admin_headers, inventory, monkeypatch):
    await _problem_with_reference(JUDGE, judge=True)
    inventory.content = b"SQLite format 3\x00"
    result = (await client.get("/api/v1/admin/resources/preview", headers=admin_headers,
                               params={"object_key": JUDGE})).json()["data"]
    assert result["content"] is None
    async def unavailable(db, *, strict):
        raise ValueError("Malformed reference metadata")
    monkeypatch.setattr(resources, "scan_referenced_keys", unavailable)
    result = (await client.get("/api/v1/admin/resources?refresh=true", headers=admin_headers)).json()["data"]
    assert not result["scan_complete"] and all(row["status"] == "unknown" for row in result["items"])


@pytest.mark.no_db
def test_metadata_paginates_without_downloading_and_never_truncates():
    storage = S3Storage()
    storage._client = client = Mock()
    client.get_paginator.return_value.paginate.return_value = [
        {"Contents": [{"Key": PUBLIC, "Size": 30, "LastModified": OLD, "ETag": '"a"'}]},
        {"Contents": [{"Key": INBOX, "Size": 10, "LastModified": OLD, "ETag": '"b"'}]},
    ]
    assert [obj.object_key for obj in storage.list_resource_metadata()] == [PUBLIC, INBOX]
    client.get_object.assert_not_called()
    client.create_bucket.assert_not_called()
    with pytest.raises(OSError):
        storage.list_resource_metadata(limit=1)


async def test_avatars_with_thumbnail_query_and_fragment_protect_original(client, admin_headers, inventory):
    async with SessionLocal() as db:
        admin = (await db.scalars(select(User).where(User.email == "admin@pigeonoj.dev"))).one()
        admin.avatar_url = f"/api/v1/files/{PUBLIC}?w=96#avatar"
        await db.commit()
    result = (await client.get("/api/v1/admin/resources?refresh=true", headers=admin_headers)).json()["data"]
    states = {row["object_key"]: row["status"] for row in result["items"]}
    assert states[PUBLIC] == states[THUMB] == "referenced"
