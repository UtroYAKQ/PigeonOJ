"""Real PostgreSQL + synthetic SDK calls only. Nothing is physically erased."""

import asyncio
import hashlib
from datetime import datetime, timedelta, timezone
from uuid import UUID
from unittest.mock import Mock

import pytest
from sqlalchemy import text

from app.core.database import SessionLocal
from app.core.storage import S3Storage
from app.core.storage_catalog_io import family_lock, storage_transaction
from app.services import storage_guard
from .conftest import api_login


async def state(db):
    await db.execute(text("INSERT INTO storage_catalog_state (id) VALUES (1) ON CONFLICT DO NOTHING"))


async def test_standalone_and_reentrant_dedup_register_lease_and_derived():
    storage = S3Storage()
    storage._client = client = Mock()
    payload = b"test"
    key = "blobs/public/" + hashlib.sha256(payload).hexdigest()
    old = datetime.now(timezone.utc) - timedelta(days=365)
    client.head_object.side_effect = [
        {"ContentLength": 4, "LastModified": old, "ETag": '"etag"'},
        {"ContentLength": 4, "LastModified": old, "ETag": '"etag"'},
        {"ContentLength": 4, "LastModified": old, "ETag": '"thumb"'},
    ]
    client.put_object.return_value = {"ETag": '"thumb"'}
    a = await storage.put_bytes("users/a.png", payload, "image/png")
    async with SessionLocal.begin() as db:
        await db.execute(
            text("UPDATE storage_objects SET touched_at=:old WHERE object_key=:key"), {"old": old, "key": key}
        )
        # Simulate an importing request that already locked the first case's hash.
        await family_lock(db, key)
        with storage_transaction(db):
            b = await storage.put_bytes("users/b.png", payload, "image/png")
            await storage.put_derived(key + "@w96.webp", b"webp", "image/webp")
        assert a == b
        rows = (
            (
                await db.execute(
                    text("""
            SELECT base_key,kind,state,touched_at,last_modified FROM storage_objects ORDER BY kind
        """)
                )
            )
            .mappings()
            .all()
        )
        assert len(rows) == 2
        assert [(r["base_key"], r["kind"], r["state"]) for r in rows] == [
            (key, "public", "present"),
            (key, "thumbnail", "present"),
        ]
        assert rows[0]["touched_at"] > old and rows[0]["last_modified"] == old
    assert client.put_object.call_count == 1
    assert client.head_object.call_count == 3
    assert not hasattr(storage, "delete")
    client.delete_object.assert_not_called()
    client.delete_objects.assert_not_called()


async def test_bounded_reconcile_preserves_cursor_dedup_and_tombstones(monkeypatch):
    store = S3Storage()
    store._client = s3 = Mock()
    monkeypatch.setattr(storage_guard, "get_storage", lambda: store)
    old = datetime.now(timezone.utc) - timedelta(days=45)
    root = "blobs/public/" + "a" * 64
    missing = "blobs/private/" + "c" * 64

    def obj(key):
        return {"Key": key, "Size": 123, "LastModified": old, "ETag": '"x"'}

    s3.list_objects_v2.side_effect = [
        {"Contents": [obj(root), obj(root + "@w96.webp")], "IsTruncated": True, "NextContinuationToken": "next"},
        {"Contents": [obj(root), obj(missing), obj("legacy/image.png")], "IsTruncated": False},
    ]
    async with SessionLocal.begin() as db:
        await state(db)
        await db.execute(
            text("""
            INSERT INTO storage_objects(object_key,base_key,kind,state)
            VALUES (:key,:key,'private','deleted')
        """),
            {"key": missing},
        )
        assert await storage_guard.reconcile_metadata_page(db) == {"complete": False, "processed": 2}
    async with SessionLocal.begin() as db:
        assert await db.scalar(text("SELECT cursor FROM storage_catalog_state")) == "next"
        assert await storage_guard.reconcile_metadata_page(db) == {"complete": True, "processed": 3}
        assert await db.scalar(text("SELECT count(*) FROM storage_objects")) == 4
        assert (
            await db.scalar(text("SELECT state FROM storage_objects WHERE object_key=:key"), {"key": missing})
            == "deleted"
        )
        assert (await db.execute(text("SELECT metadata_complete, cursor FROM storage_catalog_state"))).one() == (
            True,
            None,
        )
    assert len(s3.list_objects_v2.call_args_list) == 2
    assert s3.list_objects_v2.call_args_list[1].kwargs == {
        "Bucket": store.bucket,
        "MaxKeys": 200,
        "ContinuationToken": "next",
    }
    for name in ("get_object", "head_bucket", "create_bucket", "delete_object", "delete_objects"):
        getattr(s3, name).assert_not_called()


async def test_concurrent_dedup_cannot_cross_family_fence():
    store = S3Storage()
    store._client = s3 = Mock()
    payload = b"reused"
    key = "blobs/private/" + hashlib.sha256(payload).hexdigest()
    async with SessionLocal() as db:
        await family_lock(db, key)
        await db.execute(
            text("""
            INSERT INTO storage_objects(object_key,base_key,kind,state)
            VALUES (:key,:key,'private','deleting')
        """),
            {"key": key},
        )
        pending = asyncio.create_task(store.put_bytes("problems/test", payload, "text/plain"))
        await asyncio.sleep(0.03)
        assert not pending.done()
        s3.head_object.assert_not_called()
        await db.commit()
    with pytest.raises(OSError):
        await asyncio.wait_for(pending, 5)
    s3.head_object.assert_not_called()
    s3.put_object.assert_not_called()


async def test_operations_are_admin_only_and_unconfirmed_cleanup_rejected(client):
    token = await api_login(client, "user@pigeonoj.dev", "User@123")
    response = await client.post("/api/v1/admin/resources/reconcile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert (
        await client.post(
            "/api/v1/admin/resources/cleanup",
            headers={"Authorization": f"Bearer {token}"},
            json={"object_key": "x", "confirm": True},
        )
    ).status_code == 403
    admin_token = await api_login(client, "admin@pigeonoj.dev", "Admin@123")
    response = await client.post(
        "/api/v1/admin/resources/cleanup",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"object_key": "blobs/private/" + "f" * 64, "confirm": False},
    )
    assert response.status_code == 409


async def candidate(db, realm="private", payload=b"candidate"):
    await state(db)
    await db.execute(text("UPDATE storage_catalog_state SET metadata_complete=true,references_complete=true"))
    key = f"blobs/{realm}/" + hashlib.sha256(payload).hexdigest()
    old = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=60)
    await db.execute(
        text("""
        INSERT INTO storage_objects(object_key, base_key, kind, state, size, touched_at,last_modified,etag)
        VALUES (:key,:key,:realm,'present',9,:old,:old,'"old"')
    """),
        {"key": key, "old": old, "realm": realm},
    )
    return key, old


async def test_confirmed_single_key_conditional_delete_and_head_verification(client, monkeypatch):
    from botocore.exceptions import ClientError

    async with SessionLocal.begin() as db:
        key, old = await candidate(db, realm="inbox")
    storage = S3Storage()
    monkeypatch.setattr(storage_guard, "get_storage", lambda: storage)
    storage._client = s3 = Mock()
    s3.get_bucket_versioning.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}
    s3.delete_object.return_value = {"ResponseMetadata": {"HTTPStatusCode": 204}}
    head = {"ContentLength": 9, "LastModified": old, "ETag": '"old"'}
    s3.head_object.side_effect = [head, head, ClientError({"Error": {"Code": "404"}}, "HeadObject")]
    token = await api_login(client, "admin@pigeonoj.dev", "Admin@123")
    from app.core.middlewares import audit_log_writer

    audit_records = []

    async def capture(record, *, required):
        audit_records.append(record)

    monkeypatch.setattr(audit_log_writer, "enqueue", capture)
    r = await client.post(
        "/api/v1/admin/resources/cleanup",
        headers={"Authorization": f"Bearer {token}"},
        json={"object_key": key, "confirm": True},
    )
    assert audit_records[-1].extra["resource_cleanup"] == {"object_key": key, "retry": False}
    assert audit_records[-1].request_id == r.headers["x-request-id"]
    assert r.status_code == 200 and r.json()["data"] == {"removed": True}, r.text
    s3.delete_object.assert_called_once_with(Bucket=storage.bucket, Key=key, IfMatch='"old"')
    s3.delete_objects.assert_not_called()
    assert s3.head_object.call_count == 3
    async with SessionLocal() as db:
        row = (
            (
                await db.execute(
                    text("""SELECT state,cleanup_requested_by,cleanup_request_id,
            cleanup_requested_at,cleanup_completed_by,cleanup_completion_request_id,cleanup_completed_at
            FROM storage_objects WHERE object_key=:key"""),
                    {"key": key},
                )
            )
            .mappings()
            .one()
        )
        admin_id = await db.scalar(text("SELECT id FROM users WHERE email='admin@pigeonoj.dev'"))
        assert row["state"] == "deleted"
        assert row["cleanup_requested_by"] == row["cleanup_completed_by"] == admin_id
        assert row["cleanup_request_id"] == row["cleanup_completion_request_id"] == r.headers["x-request-id"]
        assert row["cleanup_requested_at"] <= row["cleanup_completed_at"]


@pytest.mark.parametrize(
    "why",
    ["public", "unsigned-head", "fresh", "references", "unfinished", "derived", "version-changed", "uncertain-delete"],
)
async def test_cleanup_fails_closed(why, monkeypatch):
    import uuid
    from app.core.exceptions import APIError

    storage = Mock()
    monkeypatch.setattr(storage_guard, "get_storage", lambda: storage)
    async with SessionLocal.begin() as db:
        key, old = await candidate(db, realm="public" if why == "public" else "private")
        if why == "unsigned-head":
            await db.execute(text("UPDATE storage_objects SET etag=NULL"))
        elif why == "fresh":
            await db.execute(text("UPDATE storage_objects SET touched_at=now()"))
        elif why == "references":
            await db.execute(
                text("INSERT INTO storage_references VALUES (:key,'test_cases',:id)"), {"key": key, "id": uuid.uuid4()}
            )
        elif why == "unfinished":
            await db.execute(text("UPDATE storage_catalog_state SET references_complete=false"))
        elif why == "derived":
            await db.execute(
                text("""
                INSERT INTO storage_objects(object_key,base_key,kind)
                VALUES (:k,:base,'other')
            """),
                {"k": key + "-variant", "base": key},
            )
    storage.inspect_object.return_value = {
        "ContentLength": 9,
        "LastModified": old,
        "ETag": '"other"' if why == "version-changed" else '"old"',
    }
    storage.delete_matching.side_effect = OSError("unconfirmed conditional request")
    async with SessionLocal() as db:
        with pytest.raises(APIError) as err:
            await storage_guard.StorageInventoryService(db).cleanup(
                key, True, actor_id=UUID(int=1), request_id="synthetic"
            )
        assert err.value.http_status == (503 if why == "uncertain-delete" else 409)
    async with SessionLocal() as db:
        status = await db.scalar(text("SELECT state FROM storage_objects WHERE object_key=:key"), {"key": key})
    assert status == ("deleting" if why == "uncertain-delete" else "present")
    if why != "uncertain-delete":
        storage.delete_matching.assert_not_called()
    if why not in ("version-changed", "uncertain-delete"):
        storage.inspect_object.assert_not_called()


async def test_dedup_before_cleanup_preserves_upload_grace(monkeypatch):
    from app.core.exceptions import APIError

    store = S3Storage()
    store._client = s3 = Mock()
    async with SessionLocal.begin() as db:
        key, old = await candidate(db)
    monkeypatch.setattr(storage_guard, "get_storage", lambda: store)
    s3.head_object.return_value = {"ContentLength": 9, "LastModified": old, "ETag": '"old"'}
    async with SessionLocal() as upload, SessionLocal() as cleanup:
        with storage_transaction(upload):
            await store.put_bytes("problems/test", b"candidate", "text/plain")
        pending = asyncio.create_task(
            storage_guard.StorageInventoryService(cleanup).cleanup(
                key, True, actor_id=UUID(int=1), request_id="synthetic"
            )
        )
        await asyncio.sleep(0.03)
        assert not pending.done()
        await upload.commit()
        with pytest.raises(APIError) as rejected:
            await asyncio.wait_for(pending, 5)
        assert rejected.value.http_status == 409
    s3.delete_object.assert_not_called()


async def test_live_testcase_writer_cannot_cross_s3_cleanup(monkeypatch):
    import threading
    import uuid
    from sqlalchemy.exc import IntegrityError
    from app.models.problem import Problem, TestCase

    entered, release = threading.Event(), threading.Event()
    async with SessionLocal.begin() as db:
        key, old = await candidate(db)
        owner = await db.scalar(text("SELECT id FROM users LIMIT 1"))
        prob = Problem(title="synthetic", description="synthetic", owner_id=owner)
        db.add(prob)
        await db.flush()
        case = TestCase(id=uuid.uuid4(), problem_id=prob.id, input_oss_id="synthetic", sort_order=1)
        db.add(case)
        await db.flush()
        case_id = case.id
    store = Mock()
    store.inspect_object.return_value = {"ContentLength": 9, "LastModified": old, "ETag": '"old"'}

    def synthetic_delete(*args):
        entered.set()
        assert release.wait(8)

    store.delete_matching.side_effect = synthetic_delete
    monkeypatch.setattr(storage_guard, "get_storage", lambda: store)
    async with SessionLocal() as deleting, SessionLocal() as linking:
        cleanup = asyncio.create_task(
            storage_guard.StorageInventoryService(deleting).cleanup(
                key, True, actor_id=UUID(int=1), request_id="synthetic"
            )
        )
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            add_ref = asyncio.create_task(
                linking.execute(
                    text("UPDATE test_cases SET input_oss_id=:key WHERE id=:id"), {"key": key, "id": case_id}
                )
            )
            await asyncio.sleep(0.04)
            assert not add_ref.done()
        finally:
            release.set()
        assert await asyncio.wait_for(cleanup, 5) == {"removed": True}
        with pytest.raises(IntegrityError):
            await asyncio.wait_for(add_ref, 5)
        await linking.rollback()
        assert (
            await linking.scalar(text("SELECT input_oss_id FROM test_cases WHERE id=:id"), {"id": case_id})
            == "synthetic"
        )
    store.delete_matching.assert_called_once_with(key, '"old"')


@pytest.mark.parametrize("mode", ["Enabled", "Suspended", "unconfirmed"])
async def test_nonpermanent_delete_never_authorized(mode, monkeypatch):
    from app.core.exceptions import APIError

    storage = S3Storage()
    storage._client = client = Mock()
    monkeypatch.setattr(storage_guard, "get_storage", lambda: storage)
    client.get_bucket_versioning.return_value = (
        {} if mode == "unconfirmed" else {"ResponseMetadata": {"HTTPStatusCode": 200}, "Status": mode}
    )
    async with SessionLocal.begin() as db:
        key, _ = await candidate(db)
    async with SessionLocal() as db:
        with pytest.raises(APIError) as exc:
            await storage_guard.StorageInventoryService(db).cleanup(
                key, True, actor_id=UUID(int=1), request_id="synthetic"
            )
        assert exc.value.http_status == 503
    async with SessionLocal() as db:
        assert (
            await db.scalar(text("SELECT state FROM storage_objects WHERE object_key=:key"), {"key": key}) == "present"
        )
    client.delete_object.assert_not_called()
    client.head_object.assert_not_called()


async def _mark_pending(key):
    async with SessionLocal.begin() as db:
        await db.execute(
            text("UPDATE storage_objects SET state='deleting' WHERE object_key=:key"),
            {"key": key},
        )


async def _cleanup_state(key):
    async with SessionLocal() as db:
        return await db.scalar(
            text("SELECT state FROM storage_objects WHERE object_key=:key"),
            {"key": key},
        )


def _fake_cleanup_store(monkeypatch, old):
    storage = S3Storage()
    storage._client = s3 = Mock()
    monkeypatch.setattr(storage_guard, "get_storage", lambda: storage)
    s3.get_bucket_versioning.return_value = {"ResponseMetadata": {"HTTPStatusCode": 200}}
    s3.head_object.return_value = {
        "ContentLength": 9,
        "LastModified": old,
        "ETag": '"old"',
    }
    s3.delete_object.return_value = {"ResponseMetadata": {"HTTPStatusCode": 204}}
    return storage, s3


async def test_cleanup_failure_explicit_retry_same_key_and_catalog_flags(client, monkeypatch):
    from botocore.exceptions import ClientError

    async with SessionLocal.begin() as db:
        key, old = await candidate(db)
    storage, s3 = _fake_cleanup_store(monkeypatch, old)
    s3.delete_object.side_effect = ClientError({"Error": {"Code": "RequestTimeout"}}, "DeleteObject")
    token = await api_login(client, "admin@pigeonoj.dev", "Admin@123")
    headers = {"Authorization": f"Bearer {token}"}
    endpoint = "/api/v1/admin/resources/cleanup"
    response = await client.post(endpoint, headers=headers, json={"object_key": key, "confirm": True})
    assert response.status_code == 503
    assert await _cleanup_state(key) == "deleting"
    page = (await client.get("/api/v1/admin/resources", headers=headers)).json()["data"]
    item = next(r for r in page["items"] if r["object_key"] == key)
    assert item["cleanup_pending"] and item["can_retry_cleanup"] and not item["can_cleanup"]
    for body in (
        {"object_key": key, "confirm": False, "retry": True},
        {"object_key": key, "confirm": True},
    ):
        assert (await client.post(endpoint, headers=headers, json=body)).status_code == 409
    assert s3.delete_object.call_count == 1
    s3.delete_object.side_effect = None
    s3.head_object.side_effect = [
        s3.head_object.return_value,
        ClientError({"Error": {"Code": "404"}}, "HeadObject"),
    ]
    response = await client.post(
        endpoint,
        headers=headers,
        json={"object_key": key, "confirm": True, "retry": True},
    )
    assert response.status_code == 200 and response.json()["data"] == {"removed": True}
    assert await _cleanup_state(key) == "deleted"
    assert s3.delete_object.call_count == 2
    assert all(
        c.kwargs == {"Bucket": storage.bucket, "Key": key, "IfMatch": '"old"'} for c in s3.delete_object.call_args_list
    )


@pytest.mark.parametrize(
    "reason",
    [
        "absent",
        "bucket-absent",
        "changed",
        "head-forbidden",
        "incomplete",
        "referenced",
        "missing-fence",
    ],
)
async def test_retry_never_deletes_without_matching_metadata_and_existing_fence(reason, monkeypatch):
    import uuid
    from botocore.exceptions import ClientError
    from app.core.exceptions import APIError

    async with SessionLocal.begin() as db:
        key, old = await candidate(db)
        if reason != "missing-fence":
            await db.execute(text("UPDATE storage_objects SET state='deleting'"))
        if reason == "incomplete":
            await db.execute(text("UPDATE storage_catalog_state SET metadata_complete=false"))
        elif reason == "referenced":
            await db.execute(
                text("INSERT INTO storage_references VALUES (:key,'test_cases',:id)"),
                {"key": key, "id": uuid.uuid4()},
            )
    _storage, s3 = _fake_cleanup_store(monkeypatch, old)
    if reason in {"absent", "bucket-absent"}:
        s3.head_object.side_effect = ClientError({"Error": {"Code": "404"}}, "HeadObject")
    elif reason == "changed":
        s3.head_object.return_value = {
            "ContentLength": 9,
            "LastModified": old,
            "ETag": '"changed"',
        }
    elif reason == "head-forbidden":
        s3.head_object.side_effect = ClientError({"Error": {"Code": "403"}}, "HeadObject")
    if reason == "bucket-absent":
        s3.get_bucket_versioning.side_effect = [
            s3.get_bucket_versioning.return_value,
            ClientError({"Error": {"Code": "NoSuchBucket"}}, "GetBucketVersioning"),
        ]
    async with SessionLocal() as db:
        service = storage_guard.StorageInventoryService(db)
        if reason == "absent":
            assert await service.cleanup(key, True, True, actor_id=UUID(int=1), request_id="synthetic-retry") == {
                "removed": True
            }
        else:
            with pytest.raises(APIError) as error:
                await service.cleanup(key, True, True, actor_id=UUID(int=1), request_id="synthetic-retry")
            assert error.value.http_status == (503 if reason in {"bucket-absent", "head-forbidden"} else 409)
    s3.delete_object.assert_not_called()
    expected = "deleted" if reason == "absent" else "present" if reason == "missing-fence" else "deleting"
    assert await _cleanup_state(key) == expected


@pytest.mark.parametrize(
    "realm,suffix",
    [
        ("private", "@unexpected"),
        ("inbox", ".webp"),
        ("inbox", "/part"),
        ("private", "-copy"),
    ],
)
async def test_unknown_derived_is_bound_to_safe_family(client, monkeypatch, realm, suffix):
    async with SessionLocal.begin() as db:
        key, old = await candidate(db, realm=realm)
    _storage, s3 = _fake_cleanup_store(monkeypatch, old)
    sibling = key + suffix
    s3.list_objects_v2.return_value = {
        "Contents": [{"Key": sibling, "Size": 4, "LastModified": old, "ETag": '"sibling"'}],
        "IsTruncated": False,
    }
    async with SessionLocal.begin() as db:
        assert (await storage_guard.reconcile_metadata_page(db))["complete"]
        assert (
            await db.execute(
                text("SELECT kind,base_key FROM storage_objects WHERE object_key=:k"),
                {"k": sibling},
            )
        ).one() == ("other", key)
    token = await api_login(client, "admin@pigeonoj.dev", "Admin@123")
    headers = {"Authorization": f"Bearer {token}"}
    page = (await client.get("/api/v1/admin/resources", headers=headers)).json()["data"]
    assert not next(r for r in page["items"] if r["object_key"] == key)["can_cleanup"]
    assert (
        await client.post(
            "/api/v1/admin/resources/cleanup",
            headers=headers,
            json={"object_key": key, "confirm": True},
        )
    ).status_code == 409
    s3.delete_object.assert_not_called()
