"""PostgreSQL resource catalog and bounded, permission-checked previews."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from dataclasses import dataclass
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.problem import Problem, TestCase as ProblemTestCase
from app.models.storage_catalog import StorageCatalogState, StorageObject, StorageReference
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


@dataclass
class ObjectMetadata:
    object_key: str
    size: int
    last_modified: datetime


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
    def inspect_metadata_page(self, *_):
        self.scans += 1
        raise AssertionError("GET must never enumerate RustFS")

    def list_resource_metadata(self):
        self.scans += 1
        raise AssertionError("GET must never enumerate RustFS")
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


async def _seed_catalog(inventory, *, references_complete=True, metadata_complete=True,
                        owned_origins=None):
    async with SessionLocal() as db:
        state = await db.get(StorageCatalogState, 1)
        if state is None:
            state = StorageCatalogState(id=1)
            db.add(state)
        state.references_complete = references_complete
        state.metadata_complete = metadata_complete
        state.scanned_at = datetime.now(UTC) if metadata_complete else None
        state.owned_origins = ["https://www.youtro.top"] if owned_origins is None else owned_origins
        for obj in inventory.objects:
            kind, base = resources.managed_blob_kind_and_base(obj.object_key)
            db.add(StorageObject(
                object_key=obj.object_key, base_key=base, kind=kind, size=obj.size,
                last_modified=obj.last_modified, touched_at=obj.last_modified,
                state="present", etag='"etag"',
            ))
        await db.flush()
        db.add_all([
            StorageReference(object_key=PUBLIC, source_type="problems", source_id=uuid4()),
            StorageReference(object_key=PUBLIC, source_type="problems", source_id=uuid4()),
            StorageReference(object_key=PUBLIC, source_type="solutions", source_id=uuid4()),
        ])
        await db.commit()


async def _get_catalog(client, headers, **params):
    response = await client.get("/api/v1/admin/resources", headers=headers, params=params)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    return response.json()["data"]


async def test_catalog_admin_only_sql_pagination_and_family_reference_counts(
    client, admin_headers, user_headers, inventory,
):
    await _seed_catalog(inventory)
    url = "/api/v1/admin/resources"
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url, headers=user_headers)).status_code == 403
    assert (await client.get(url + "/preview", headers=user_headers, params={"object_key": JUDGE})).status_code == 403
    assert (await client.post(url + "/cleanup/preview", headers=admin_headers)).status_code == 404
    assert (await client.post(url + "/cleanup", headers=user_headers, json={"object_key": JUDGE, "confirm": True})).status_code == 403
    result = await _get_catalog(client, admin_headers)
    assert result["summary"] == {"count": 6, "bytes": 1974, "referenced_count": 2, "unreferenced_count": 3}
    rows = {row["object_key"]: row for row in result["items"]}
    assert {key: row["status"] for key, row in rows.items()} == {
        PUBLIC: "referenced", THUMB: "referenced", JUDGE: "unreferenced",
        FRESH: "unreferenced", INBOX: "unreferenced", LEGACY: "unknown",
    }
    assert result["scan_complete"] and result["references_complete"] and result["metadata_complete"]
    for key in (PUBLIC, THUMB):
        assert rows[key]["reference_count"] == 3
        assert rows[key]["reference_sources"] == [
            {"source_type": "problems", "count": 2}, {"source_type": "solutions", "count": 1},
        ]
        assert not rows[key]["can_cleanup"]
    for key in (FRESH, LEGACY):
        assert not rows[key]["can_cleanup"]
    assert rows[JUDGE]["reference_sources"] == [] and rows[JUDGE]["reference_count"] == 0
    assert rows[JUDGE]["can_cleanup"]
    assert "source_id" not in str(result) and not any("url" in row for row in result["items"])
    page = await _get_catalog(client, admin_headers, kind="private", status="unreferenced", page_size=1)
    assert page["total"] == 1 and page["items"][0]["object_key"] == JUDGE
    # A second page does not rerun storage I/O, and summaries remain global.
    all_paged = []
    for index in range(1, 4):
        data = await _get_catalog(client, admin_headers, page=index, page_size=2)
        assert data["total"] == 6 and data["summary"] == result["summary"]
        all_paged.extend(data["items"])
    assert all_paged == result["items"]
    empty = await _get_catalog(client, admin_headers, page=999999, page_size=2)
    assert empty["total"] == 6 and empty["items"] == [] and empty["summary"] == result["summary"]
    refreshed = await _get_catalog(client, admin_headers, refresh=True)
    assert refreshed["items"] == result["items"]
    assert inventory.scans == 0 and not inventory.reads


async def test_literal_keyword_filters_and_summary_are_consistent(client, admin_headers, inventory):
    await _seed_catalog(inventory)
    async with SessionLocal() as db:
        db.add_all([
            StorageObject(object_key=key, base_key=key, kind="other", state="present", size=12)
            for key in ("legacy/%_literal", "legacy/another")
        ])
        await db.commit()
    partial = await _get_catalog(client, admin_headers, keyword="%_", kind="other", status="unknown")
    assert partial["total"] == 1 and partial["items"][0]["object_key"] == "legacy/%_literal"
    assert partial["summary"]["count"] == 8
    missing = await _get_catalog(client, admin_headers, keyword="not-found")
    assert missing["total"] == 0 and missing["items"] == []
    assert missing["summary"] == partial["summary"]
    assert inventory.scans == 0


@pytest.mark.parametrize("references_complete,metadata_complete", [(False, True), (True, False), (False, False)])
async def test_incomplete_catalog_never_claims_unknown_objects_are_unreferenced(
    client, admin_headers, inventory, references_complete, metadata_complete,
):
    await _seed_catalog(inventory, references_complete=references_complete, metadata_complete=metadata_complete)
    result = await _get_catalog(client, admin_headers)
    assert not result["scan_complete"]
    assert result["references_complete"] is references_complete
    assert result["metadata_complete"] is metadata_complete
    assert result["summary"]["referenced_count"] == 2
    assert result["summary"]["unreferenced_count"] == 0
    rows = {row["object_key"]: row for row in result["items"]}
    assert rows[PUBLIC]["status"] == "referenced" and rows[THUMB]["reference_count"] == 3
    assert {rows[key]["status"] for key in (JUDGE, FRESH, INBOX, LEGACY)} == {"unknown"}
    assert not any(row["can_cleanup"] for row in rows.values())
    filtered = await _get_catalog(client, admin_headers, status="unreferenced")
    assert filtered["total"] == 0 and filtered["items"] == []
    assert not filtered["scan_complete"]
    assert inventory.scans == 0


async def test_unconfirmed_metadata_tombstones_and_unconfigured_origins(client, admin_headers, inventory):
    await _seed_catalog(inventory, owned_origins=[])
    missing = "blobs/private/" + "e" * 64
    deleted = "blobs/private/" + "f" * 64
    async with SessionLocal() as db:
        db.add_all([
            StorageObject(object_key=missing, base_key=missing, kind="private", state="unknown"),
            StorageObject(object_key=deleted, base_key=deleted, kind="private", state="deleted", size=123),
        ])
        await db.flush()
        db.add(StorageReference(object_key=missing, source_type="test_cases", source_id=uuid4()))
        await db.commit()
    result = await _get_catalog(client, admin_headers)
    rows = {row["object_key"]: row for row in result["items"]}
    assert deleted not in rows and result["summary"]["count"] == 7 and result["summary"]["bytes"] == 1974
    assert rows[missing]["status"] == "referenced" and rows[missing]["reference_count"] == 1
    assert rows[missing]["size"] is None and rows[missing]["last_modified"] is None
    assert not rows[missing]["can_cleanup"]
    assert rows[FRESH]["status"] == "unknown" and not rows[FRESH]["can_cleanup"]
    assert inventory.scans == 0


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


async def test_binary_preview_does_not_expose_binary_content(client, admin_headers, inventory):
    await _problem_with_reference(JUDGE, judge=True)
    inventory.content = b"SQLite format 3\x00"
    result = (await client.get("/api/v1/admin/resources/preview", headers=admin_headers,
                               params={"object_key": JUDGE})).json()["data"]
    assert result["content"] is None


async def test_avatar_reference_updates_catalog_and_thumbnail_family(client, admin_headers, inventory):
    await _seed_catalog(inventory)
    async with SessionLocal() as db:
        admin = (await db.scalars(select(User).where(User.email == "admin@pigeonoj.dev"))).one()
        admin.avatar_url = f"/api/v1/files/{PUBLIC}?w=96#avatar"
        await db.commit()
    result = await _get_catalog(client, admin_headers)
    rows = {row["object_key"]: row for row in result["items"]}
    for key in (PUBLIC, THUMB):
        assert rows[key]["reference_count"] == 4
        assert rows[key]["reference_sources"][-1] == {"source_type": "users", "count": 1}
        assert rows[key]["status"] == "referenced"
        assert not rows[key]["can_cleanup"]
    assert inventory.scans == 0


async def test_old_public_or_thumbnail_not_cleanup_candidates_even_without_references(client, admin_headers, inventory):
    await _seed_catalog(inventory)
    key = "blobs/public/" + "e" * 64
    async with SessionLocal() as db:
        db.add_all([
            StorageObject(object_key=key, base_key=key, kind="public", state="present", size=50,
                          last_modified=OLD, touched_at=OLD, etag='"public-etag"'),
            StorageObject(object_key=key + "@w96.webp", base_key=key, kind="thumbnail", state="present", size=20,
                          last_modified=OLD, touched_at=OLD, etag='"thumb-etag"'),
        ])
        await db.commit()
    result = await _get_catalog(client, admin_headers, keyword="eeeeeeee")
    assert result["total"] == 2
    assert all(row["status"] == "unreferenced" and not row["can_cleanup"] for row in result["items"])
