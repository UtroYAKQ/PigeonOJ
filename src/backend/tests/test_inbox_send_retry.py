"""Real API/database regressions for weak-network retries and private replies."""

import asyncio
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from PIL import Image
from sqlalchemy import func, select, update

from app.core.database import SessionLocal
from app.core.redis import get_redis
from app.models.inbox import Conversation, Message
from app.models.user import User

from .test_community import _user_headers
from .test_files import PNG_BYTES


BASE = "/api/v1/inbox"


async def user_id(client, headers):
    return (await client.get("/api/v1/users/me", headers=headers)).json()["data"]["id"]


async def release_rate(uid):
    await get_redis().delete("inbox:send:" + uid)


async def history(client, headers, peer, **params):
    response = await client.get(f"{BASE}/conversations/{peer}", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def unread(client, headers):
    return (await client.get(BASE + "/unread-count", headers=headers)).json()["data"]["private_message"]


@pytest.mark.asyncio
async def test_atomic_retries_do_not_duplicate_message_image_or_unread(
    client, admin_headers, user_headers, fake_storage, monkeypatch
):
    admin = await user_id(client, admin_headers)
    url = f"{BASE}/conversations/{admin}"
    token = str(uuid4())
    data = {"client_message_id": token, "content": "**hello** ![image](attachment:0)"}
    upload = [("images", ("x.png", PNG_BYTES, "image/png"))]
    original_put = fake_storage.put_bytes
    writing = asyncio.Event()
    release = asyncio.Event()

    async def delayed_put(*args):
        writing.set()
        await release.wait()
        return await original_put(*args)

    monkeypatch.setattr(fake_storage, "put_bytes", delayed_put)

    async def send():
        return await client.post(url, headers=user_headers, data=data, files=upload)

    first = asyncio.create_task(send())
    await asyncio.wait_for(writing.wait(), timeout=10)
    second = asyncio.create_task(send())
    try:
        await asyncio.sleep(0.05)
        # The duplicate is waiting for the first transaction, not a second upload.
        assert not second.done()
    finally:
        release.set()
    a, b = await asyncio.gather(first, second)
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    value = a.json()["data"]
    assert b.json()["data"] == value
    assert value["client_message_id"] == token and value["image_count"] == 1 and value["reply_to"] is None
    assert len(fake_storage.puts) == 1
    assert await unread(client, admin_headers) == 1
    async with SessionLocal() as db:
        assert await db.scalar(select(func.count(Message.id))) == 1
        row = await db.get(Message, UUID(value["id"]))
        thread = await db.get(Conversation, row.conversation_id)
        assert thread.last_seq == row.seq
    # Replay does not advance sequence, upload quota, read cursor or unread count.
    assert (await client.post(f"{BASE}/messages/{value['id']}/read", headers=admin_headers)).status_code == 200
    assert (await send()).json()["data"] == value
    assert await unread(client, admin_headers) == 0
    assert len(fake_storage.puts) == 1
    # UUID must not be reused for another peer, content, attachment or quote.
    third = await _user_headers(client, "inbox-retry-third@example.com")
    third_id = await user_id(client, third)
    other_png = BytesIO()
    Image.new("RGB", (2, 2), color="red").save(other_png, format="PNG")
    cases = [
        (f"{BASE}/conversations/{third_id}", data, upload),
        (url, {**data, "content": "changed ![image](attachment:0)"}, upload),
        (url, data, [("images", ("x.png", other_png.getvalue(), "image/png"))]),
        (url, {**data, "reply_to_id": value["id"]}, upload),
    ]
    for endpoint, payload, images in cases:
        conflict = await client.post(endpoint, headers=user_headers, data=payload, files=images)
        assert conflict.status_code == 409 and conflict.json()["code"] == 3002, conflict.text
        assert value["id"] not in conflict.text
    assert len((await history(client, user_headers, admin))["items"]) == 1
    assert not (await history(client, user_headers, third_id))["items"]
    assert len(fake_storage.puts) == 1


@pytest.mark.asyncio
async def test_completed_retry_survives_waiting_reply_and_block(client, admin_headers, user_headers):
    admin, uid = await user_id(client, admin_headers), await user_id(client, user_headers)
    url = f"{BASE}/conversations/{admin}"
    payload = {"client_message_id": str(uuid4()), "content": "same text"}
    saved = []
    for _ in range(3):
        await release_rate(uid)
        payload["client_message_id"] = str(uuid4())
        response = await client.post(url, headers=user_headers, data=payload)
        assert response.status_code == 200, response.text
        saved.append(response.json()["data"])
    assert len({m["id"] for m in saved}) == 3, "identical text in distinct logical sends is allowed"
    assert (await history(client, user_headers, admin))["waiting_reply"]
    assert (await client.post(url, headers=user_headers, data=payload)).json()["data"] == saved[-1]
    assert (await client.put(f"{BASE}/blocks/{uid}", headers=admin_headers)).status_code == 200
    assert (await client.post(url, headers=user_headers, data=payload)).json()["data"] == saved[-1]
    await release_rate(uid)
    denied = await client.post(url, headers=user_headers, data={**payload, "client_message_id": str(uuid4())})
    assert denied.status_code == 409
    assert await unread(client, admin_headers) == 3


@pytest.mark.asyncio
async def test_quote_scoped_history_latest_and_removed_source(client, admin_headers, user_headers, fake_storage):
    admin, uid = await user_id(client, admin_headers), await user_id(client, user_headers)
    first_url = f"{BASE}/conversations/{uid}"
    key = str(uuid4())
    original = await client.post(
        first_url,
        headers=admin_headers,
        data={"content": "original ![image](attachment:0)", "client_message_id": key},
        files=[("images", ("x.png", PNG_BYTES, "image/png"))],
    )
    assert original.status_code == 200, original.text
    source = original.json()["data"]
    mid = source["id"]
    quote = dict(id=mid, sender_id=admin, content=source["content"], image_count=1)
    url = f"{BASE}/conversations/{admin}"
    # UUID namespace is per sending user: another sender can use this UUID.
    payload = {"content": "reply", "client_message_id": key, "reply_to_id": mid}
    result = await client.post(url, headers=user_headers, data=payload)
    assert result.status_code == 200, result.text
    reply = result.json()["data"]
    assert reply["reply_to"] == quote and reply["id"] != mid
    assert reply["client_message_id"] == key
    assert "image_keys" not in result.text and "request_fingerprint" not in result.text
    assert (await client.post(url, headers=user_headers, data=payload)).json()["data"] == reply
    # Quote must be returned even when the page only contains the reply.
    for viewer, peer in ((user_headers, admin), (admin_headers, uid)):
        assert (await history(client, viewer, peer, after=mid))["items"] == [reply]
        latest = (await client.get(BASE + "/conversations", headers=viewer)).json()["data"]["items"][0]["latest"]
        assert latest == reply
    third = await _user_headers(client, "inbox-quote-third@example.com")
    third_id = await user_id(client, third)
    for endpoint, sender in (
        (f"{BASE}/conversations/{third_id}", user_headers),
        (first_url, third),
    ):
        await release_rate(await user_id(client, sender))
        rejected = await client.post(endpoint, headers=sender, data={"content": "steal", "reply_to_id": mid})
        assert rejected.status_code == 404 and rejected.json()["code"] == 3001, rejected.text
        assert "original" not in rejected.text
    # Source redaction also removes quoted content and attachments, not just the original bubble.
    async with SessionLocal() as db:
        await db.execute(update(Message).where(Message.id == UUID(mid)).values(removed=True))
        await db.commit()
    view = (await history(client, user_headers, admin))["items"]
    assert view[0]["content"] is None and view[0]["image_count"] == 0 and view[1]["reply_to"] is None
    assert (await client.post(url, headers=user_headers, data=payload)).json()["data"]["reply_to"] is None
    assert (await client.get(f"{BASE}/messages/{mid}/images/0", headers=user_headers)).status_code == 404
    await release_rate(uid)
    assert (
        await client.post(url, headers=user_headers, data={**payload, "client_message_id": str(uuid4())})
    ).status_code == 404


@pytest.mark.asyncio
async def test_retry_after_failed_upload_can_complete_once(
    client, admin_headers, user_headers, fake_storage, monkeypatch
):
    admin, uid = await user_id(client, admin_headers), await user_id(client, user_headers)
    url = f"{BASE}/conversations/{admin}"
    data = {"client_message_id": str(uuid4()), "content": "retry ![image](attachment:0)"}
    upload = [("images", ("x.png", PNG_BYTES, "image/png"))]
    original = fake_storage.put_bytes

    async def fail(*args):
        raise OSError("simulated upstream failure")

    monkeypatch.setattr(fake_storage, "put_bytes", fail)
    failed = await client.post(url, headers=user_headers, data=data, files=upload)
    assert failed.status_code == 502, failed.text
    assert await unread(client, admin_headers) == 0
    monkeypatch.setattr(fake_storage, "put_bytes", original)
    await release_rate(uid)
    success = await client.post(url, headers=user_headers, data=data, files=upload)
    assert success.status_code == 200, success.text
    assert (await client.post(url, headers=user_headers, data=data, files=upload)).json()["data"] == success.json()[
        "data"
    ]
    assert await unread(client, admin_headers) == 1 and len(fake_storage.puts) == 1


@pytest.mark.asyncio
async def test_moderated_peer_history_keeps_existing_receipt_but_rejects_new_send(client, admin_headers, user_headers):
    admin, uid = await user_id(client, admin_headers), await user_id(client, user_headers)
    url = f"{BASE}/conversations/{admin}"
    data = {"client_message_id": str(uuid4()), "content": "sent before freeze"}
    sent = await client.post(url, headers=user_headers, data=data)
    assert sent.status_code == 200
    async with SessionLocal() as db:
        await db.execute(update(User).where(User.id == UUID(admin)).values(status="frozen"))
        await db.commit()
    assert (await client.post(url, headers=user_headers, data=data)).json()["data"] == sent.json()["data"]
    await release_rate(uid)
    assert (
        await client.post(url, headers=user_headers, data={**data, "client_message_id": str(uuid4())})
    ).status_code == 409
