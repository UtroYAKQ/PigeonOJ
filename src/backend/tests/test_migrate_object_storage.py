"""跨桶复制与校验不会修改源桶，目标冲突和多余对象必须可检测。"""
import hashlib
from io import BytesIO
from unittest.mock import Mock

import pytest

from scripts.migrate_object_storage import Bucket, migrate

pytestmark = pytest.mark.no_db


def bucket(name, objects):
    client = Mock()
    client.meta.endpoint_url = "https://storage.example.org"
    client.get_paginator.return_value.paginate.side_effect = lambda **_: [
        {"Contents": [{"Key": key, "Size": len(data)} for key, data in objects.items()]}
    ]
    client.get_object.side_effect = lambda Key, **_: {
        "Body": BytesIO(objects[Key]), "ContentType": "text/plain", "Metadata": {"x": "y"}
    }

    def put(Key, Body, ContentType, Metadata, **options):
        assert ContentType == "text/plain" and Metadata == {"x": "y"}
        if Key not in objects:
            assert options["IfNoneMatch"] == "*"
        objects[Key] = Body.read()

    client.put_object.side_effect = put
    return Bucket(client, name)


def test_copy_resume_sync_verify():
    key = "blobs/inbox/" + hashlib.sha256(b"data").hexdigest()
    original = {key: b"data", "legacy": b"old"}
    copied = {"legacy": b"bad"}
    source, target = bucket("source", original), bucket("target", copied)
    assert migrate(source, target, "check", 1, False)
    target.client.put_object.assert_not_called()
    assert migrate(source, target, "copy", 1, False)
    assert migrate(source, target, "copy", 1, False)
    target.client.put_object.assert_called_once()
    assert copied["legacy"] == b"bad"
    assert not migrate(source, target, "verify", 1, False)
    assert migrate(source, target, "sync", 1, False)
    assert migrate(source, target, "verify", 1, False)
    copied["extra"] = b""
    assert not migrate(source, target, "verify", 1, False)
    source.client.put_object.assert_not_called()
    source.client.delete_object.assert_not_called()
    target.client.delete_object.assert_not_called()


def test_bad_source_or_same_bucket():
    source = bucket("source", {"blobs/private/" + "0" * 64: b"bad"})
    target = bucket("target", {})
    with pytest.raises(ValueError):
        migrate(source, source, "sync", 1, False)
    assert not migrate(source, target, "copy", 1, False)
    target.client.put_object.assert_not_called()
