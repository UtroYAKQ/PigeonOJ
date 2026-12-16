from datetime import timedelta
from uuid import UUID

import pytest
from app.core.database import SessionLocal
from app.core.redis import get_redis
from app.core.storage import _realm_of
from app.models.community import Comment
from app.services.storage_maintenance import scan_referenced_keys
from app.utils.datetime import utcnow

from .test_community import _admin_id, _user_headers
from .test_files import PNG_BYTES
from .test_plaza import _create_share

BASE = "/api/v1/inbox"


@pytest.mark.asyncio
async def test_private_messages(client, admin_headers, user_headers):
    third = await _user_headers(client, "inbox@example.com")
    pid = str(await _admin_id())
    url = BASE + "/conversations/" + pid

    async def send():
        return (await client.post(url, headers=user_headers, data={"content": "  hello 🐦 "})).json()

    assert (await client.get(url)).status_code == 401
    first = await send()
    assert first["code"] == 0, first
    m = first["data"]
    uid = m["sender_id"]
    assert m["content"] == "hello 🐦"
    assert (await send())["code"] == 4002
    for expected in [0, 0, 3002]:
        await get_redis().delete("inbox:send:" + uid)
        assert (await send())["code"] == expected
    threads = (await client.get(BASE + "/conversations", headers=admin_headers)).json()["data"]
    assert threads["items"][0]["unread"] == 3
    assert not (await client.get(url, headers=third)).json()["data"]["items"]
    initial = (await client.get(url, headers=user_headers)).json()["data"]
    assert initial["is_following"] is False and initial["is_followed_by"] is False
    followed = (await client.post("/api/v1/users/" + pid + "/follow", headers=user_headers)).json()
    assert followed["code"] == 0
    one_way = (await client.get(url, headers=user_headers)).json()["data"]
    assert one_way["is_following"] is True and one_way["is_followed_by"] is False
    admin_view = (await client.get(BASE + "/conversations/" + uid, headers=admin_headers)).json()["data"]
    assert admin_view["is_following"] is False and admin_view["is_followed_by"] is True
    read = BASE + "/messages/" + m["id"] + "/read"
    await client.post(read, headers=third)

    async def count():
        return (await client.get(BASE + "/unread-count", headers=admin_headers)).json()["data"]["private_message"]

    assert await count() == 3
    await client.post(read, headers=admin_headers)
    assert await count() == 2
    incoming = BASE + "/conversations/" + uid
    assert len((await client.get(incoming + "?after=" + m["id"], headers=admin_headers)).json()["data"]["items"]) == 2
    assert (await client.post(incoming, headers=admin_headers, data={"content": "ok"})).json()["code"] == 0
    await get_redis().delete("inbox:send:" + uid)
    assert (await send())["code"] == 0
    await client.put(BASE + "/blocks/" + uid, headers=admin_headers)
    await get_redis().delete("inbox:send:" + uid)
    assert (await send())["code"] == 3002
    await client.delete(BASE + "/blocks/" + uid, headers=admin_headers)
    await client.put(BASE + "/settings", headers=admin_headers, json={"receive": "following"})
    await get_redis().delete("inbox:send:" + uid)
    assert (await send())["code"] == 3002
    followed = (await client.post("/api/v1/users/" + uid + "/follow", headers=admin_headers)).json()
    assert followed["code"] == 0
    await get_redis().delete("inbox:send:" + uid)
    assert (await send())["code"] == 0
    mutual = (await client.get(url, headers=user_headers)).json()["data"]
    assert mutual["is_following"] is True and mutual["is_followed_by"] is True
    admin_mutual = (await client.get(incoming, headers=admin_headers)).json()["data"]
    assert admin_mutual["is_following"] is True and admin_mutual["is_followed_by"] is True
    report = {"target_type": "message", "target_id": m["id"], "reason": "spam"}
    for headers in (third, user_headers):
        assert (await client.post("/api/v1/reports", headers=headers, json=report)).status_code == 404
    assert (await client.post("/api/v1/reports", headers=admin_headers, json=report)).json()["code"] == 0
    reports = "/api/v1/admin/reports"
    row = (await client.get(reports, headers=admin_headers)).json()["data"]["items"][0]
    assert row["target_summary"] is None
    detail = reports + "/" + row["id"]
    assert (await client.get(detail, headers=admin_headers)).json()["data"]["target_summary"] == m["content"]
    await client.post(detail + "/handle", headers=admin_headers, json={"action": "handled"})
    notice = (await client.get(BASE + "/system", headers=admin_headers)).json()["data"]["items"][0]
    assert notice["kind"] == "report_handled" and notice["report_type"] == "message"
    assert notice["content"] is None
    assert (await client.get(BASE + "/system", headers=user_headers)).json()["data"]["total"] == 0
    assert (await client.get(url, headers=user_headers)).json()["data"]["items"][0]["content"] is None


@pytest.mark.asyncio
async def test_plaza_pagination_and_redaction(client, admin_headers, user_headers):
    post = await _create_share(client, admin_headers)
    pid = post["id"]
    owner = UUID(await _admin_id())
    now = utcnow()
    async with SessionLocal() as db:

        def add(i, parent=None):
            row = Comment(
                user_id=owner,
                target_type="plaza_post",
                target_id=UUID(pid),
                content="seed",
                parent_id=parent,
                created_at=now - timedelta(seconds=200 - i),
            )
            db.add(row)
            return row

        for i in range(10):
            add(i)
        parent = add(10)
        await db.flush()
        for i in range(100):
            add(i + 11, parent.id)
        parent_id = str(parent.id)
        await db.commit()

    payload = {"target_type": "plaza_post", "target_id": pid, "parent_id": parent_id, "content": "private excerpt"}
    reply = (await client.post("/api/v1/comments", json=payload, headers=user_headers)).json()["data"]
    pos = (await client.get(BASE + "/comments/" + reply["id"], headers=admin_headers)).json()["data"]
    assert pos == {"page": 2, "parent_id": parent_id, "reply_page": 2}

    async def notices():
        return (await client.get(BASE + "/notifications?unread=true", headers=admin_headers)).json()["data"]["items"]

    items = await notices()
    assert len(items) == 1 and items[0]["kind"] == "comment_reply"
    await client.post(BASE + "/notifications/read?nid=" + items[0]["id"], headers=user_headers)
    assert len(await notices()) == 1
    await client.delete("/api/v1/comments/" + reply["id"], headers=user_headers)
    deleted = (await notices())[0]
    assert deleted["deleted"] and deleted["content"] is None and deleted["author"] is None
    await client.post(BASE + "/notifications/read", headers=admin_headers)
    assert not await notices()
    del payload["parent_id"]
    await client.post("/api/v1/comments", json=payload, headers=user_headers)
    assert (await notices())[0]["kind"] == "plaza_comment"
    await client.put(BASE + "/settings", json={"plaza_comment": False}, headers=admin_headers)
    other = await _user_headers(client, "plaza-inbox@example.com")
    assert (await client.post("/api/v1/comments", json=payload, headers=other)).json()["code"] == 0
    assert len(await notices()) == 1
    await client.delete("/api/v1/plaza/" + pid, headers=admin_headers)
    hidden = (await notices())[0]
    assert hidden["title"] is None and hidden["target_id"] is None and hidden["content"] is None


@pytest.mark.asyncio
async def test_platform_broadcast_and_personal_reads(client, admin_headers, user_headers):
    url = BASE + "/system"
    payload = {"title": "  维护预告 ", "content": "<b>plain text</b>"}
    assert (await client.post(url, headers=user_headers, json=payload)).json()["code"] == 2003
    assert (await client.post(url, headers=admin_headers, json={**payload, "title": " "})).status_code == 400
    resp = await client.post(url, headers=admin_headers, json=payload)
    assert resp.json()["code"] == 0, resp.text

    async def counts(headers):
        return (await client.get(BASE + "/unread-count", headers=headers)).json()["data"]

    assert await counts(user_headers) == {"interaction": 0, "private_message": 0, "system": 1, "total": 1}
    page = (await client.get(url + "?unread=true", headers=user_headers)).json()["data"]
    event = page["items"][0]
    assert event["kind"] == "system_notice" and event["title"] == "维护预告"
    assert event["content"] == payload["content"]
    await client.post(url + "/read?nid=" + event["id"], headers=user_headers)
    assert (await counts(user_headers))["total"] == 0
    assert (await counts(admin_headers))["system"] == 1
    await client.post(url + "/read", headers=admin_headers)
    assert (await client.get(url + "?unread=true", headers=admin_headers)).json()["data"]["total"] == 0
    later = await _user_headers(client, "later@example.com")
    assert (await client.get(url, headers=later)).json()["data"]["total"] == 0


@pytest.mark.asyncio
async def test_report_ignored(client, admin_headers, user_headers):
    post = await _create_share(client, admin_headers)
    report = {"target_type": "plaza_post", "target_id": post["id"], "reason": "review"}
    assert (await client.post("/api/v1/reports", headers=user_headers, json=report)).json()["code"] == 0
    reports = "/api/v1/admin/reports"
    row = (await client.get(reports, headers=admin_headers)).json()["data"]["items"][0]
    for code in (0, 3002):
        resp = await client.post(
            reports + "/" + row["id"] + "/handle", headers=admin_headers, json={"action": "ignored"}
        )
        assert resp.json()["code"] == code
    page = (await client.get(BASE + "/system", headers=user_headers)).json()["data"]
    assert page["total"] == 1 and page["items"][0]["kind"] == "report_ignored"
    assert (await client.get(BASE + "/system", headers=admin_headers)).json()["data"]["total"] == 0


@pytest.mark.asyncio
async def test_private_images(client, admin_headers, user_headers, fake_storage, monkeypatch):
    from hashlib import sha256

    original = fake_storage.put_bytes

    async def store(key, content, mime):
        assert _realm_of(key) == "inbox"
        return await original("blobs/inbox/" + sha256(content).hexdigest(), content, mime)

    monkeypatch.setattr(fake_storage, "put_bytes", store)
    other = await _user_headers(client, "images@example.com")
    pid = (await client.get("/api/v1/users/me", headers=other)).json()["data"]["id"]
    url = BASE + "/conversations/" + pid
    body = {"content": "**hello** ![image](attachment:0)"}
    photo = ("images", ("x.png", PNG_BYTES, "image/png"))
    response = await client.post(url, headers=user_headers, data=body, files=[photo])
    assert response.status_code == 200, response.text
    letter = response.json()["data"]
    assert letter["image_count"] == 1 and "blobs/" not in response.text
    key = next(iter(fake_storage.store))
    async with SessionLocal() as db:
        assert key in await scan_referenced_keys(db)
    path = BASE + "/messages/" + letter["id"] + "/images/0"
    for headers in (other, user_headers):
        image = await client.get(path, headers=headers)
        assert image.content == fake_storage.store[key][0]
        assert "no-store" in image.headers["cache-control"]
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path, headers=admin_headers)).status_code == 404
    assert (await client.get("/api/v1/files/" + key)).status_code == 404
    assert (await client.get(path[:-1] + "1", headers=other)).status_code == 404
    report = {"target_type": "message", "target_id": letter["id"], "reason": "test"}
    await client.post("/api/v1/reports", headers=other, json=report)
    rid = (await client.get("/api/v1/admin/reports", headers=admin_headers)).json()["data"]["items"][0]["id"]
    evidence = BASE + "/reports/" + rid + "/images/0"
    assert (await client.get(evidence, headers=admin_headers)).status_code == 200
    assert (await client.get(evidence, headers=other)).status_code == 403
    await client.post("/api/v1/admin/reports/" + rid + "/handle", headers=admin_headers, json={"action": "handled"})
    assert (await client.get(path, headers=other)).status_code == 404
    await get_redis().delete("inbox:send:" + letter["sender_id"])
    resp = await client.post(url, headers=user_headers, data={"content": "**hello**"})
    assert resp.json()["data"]["image_count"] == 0, resp.text
    await get_redis().delete("inbox:send:" + letter["sender_id"])
    assert (
        await client.post(url, headers=user_headers, data=body, files={"images": ("bad.png", b"bad", "image/png")})
    ).status_code == 400

    await get_redis().delete("inbox:send:" + letter["sender_id"])
    resp = await client.post(url, headers=user_headers, data=body, files=[photo])
    assert resp.json()["code"] == 0
    assert (await client.get(url, headers=user_headers)).json()["data"]["waiting_reply"] is True
    await get_redis().delete("inbox:send:" + letter["sender_id"])
    assert (await client.post(url, headers=user_headers, data=body, files=[photo])).json()["code"] == 3002
    incoming = BASE + "/conversations/" + letter["sender_id"]
    assert (await client.post(incoming, headers=other, data={"content": "ok"})).json()["code"] == 0
    assert (await client.get(url, headers=user_headers)).json()["data"]["waiting_reply"] is False
