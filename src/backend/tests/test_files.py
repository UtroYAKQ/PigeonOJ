"""公共图片上传接口测试（POST /files/upload/image + GET /files/{key}）。"""
from __future__ import annotations

import io

import httpx

def _png_bytes(width: int, height: int) -> bytes:
    """生成真实 PNG（Pillow 编码）：上传接口现校验图片可解码，需用真实图片。"""
    from PIL import Image

    img = Image.new("RGB", (width, height), (200, 100, 50))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


PNG_BYTES = _png_bytes(64, 32)


def _image_size(content: bytes) -> tuple[int, int]:
    """用 Pillow 解析尺寸（上传已统一转 WebP，不再按 PNG IHDR 偏移取宽高）。"""
    from PIL import Image

    with Image.open(io.BytesIO(content)) as img:
        return img.width, img.height


def _gif_bytes(width: int, height: int) -> bytes:
    from PIL import Image

    img = Image.new("P", (width, height), 0)
    buf = io.BytesIO()
    img.save(buf, format="GIF")
    return buf.getvalue()


async def test_upload_image_requires_auth(client: httpx.AsyncClient):
    resp = await client.post(
        "/api/v1/files/upload/image",
        files={"file": ("a.png", PNG_BYTES, "image/png")},
    )
    assert resp.status_code == 401, resp.text


async def test_upload_image_success_and_read_back(client, user_headers, fake_storage):
    resp = await client.post(
        "/api/v1/files/upload/image",
        headers=user_headers,
        files={"file": ("a.png", PNG_BYTES, "image/png")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["code"] == 0
    data = body["data"]
    assert data["url"].startswith("/api/v1/files/users/")
    assert "/images/" in data["url"]
    # 非 GIF 图片统一转 WebP 存储（PNG 原图在手机上动辄数百 KB~数 MB）
    assert data["content_type"] == "image/webp"

    # 上传对象可经公开读取接口读回（users/ 前缀白名单）
    read = await client.get(data["url"])
    assert read.status_code == 200
    assert read.headers["content-type"].startswith("image/webp")
    assert data["size"] == len(read.content)
    assert _image_size(read.content) == (64, 32)
    # 对象 key 含 uuid、内容不可变：长缓存 + ETag（首页轮播大图不重复回源）
    assert read.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert "etag" in read.headers

    # ETag 命中 If-None-Match 回 304，不再回传 body
    cached = await client.get(data["url"], headers={"If-None-Match": read.headers["etag"]})
    assert cached.status_code == 304
    assert cached.headers["cache-control"] == "public, max-age=31536000, immutable"


async def test_upload_image_rejects_non_image(client, user_headers):
    resp = await client.post(
        "/api/v1/files/upload/image",
        headers=user_headers,
        files={"file": ("a.txt", b"hello", "text/plain")},
    )
    body = resp.json()
    assert body["code"] == 1001
    assert "JPG" in body["message"]


async def test_upload_image_rejects_oversize(client, user_headers):
    big = PNG_BYTES + b"0" * (5 * 1024 * 1024)
    resp = await client.post(
        "/api/v1/files/upload/image",
        headers=user_headers,
        files={"file": ("a.png", big, "image/png")},
    )
    body = resp.json()
    assert body["code"] == 1001
    assert "5MB" in body["message"]


async def test_upload_image_downsamples_overwide(client, user_headers, fake_storage):
    """超宽图上传时等比降采样到 1920px（超大图整图解码是前端卡顿主因）。"""
    big_png = _png_bytes(8000, 4000)
    resp = await client.post(
        "/api/v1/files/upload/image",
        headers=user_headers,
        files={"file": ("big.png", big_png, "image/png")},
    )
    assert resp.json()["code"] == 0, resp.text
    url = resp.json()["data"]["url"]
    read = await client.get(url)
    assert read.status_code == 200
    assert read.headers["content-type"].startswith("image/webp")
    assert _image_size(read.content) == (1920, 960)  # 4000 * 1920 / 8000 = 960
    assert len(read.content) < len(big_png)


async def test_upload_image_rejects_pixel_bomb(client, user_headers, fake_storage, monkeypatch):
    """头部尺寸超过像素预算即拒绝，不进入 img.load() 解码。"""
    from app.services import file as file_service

    monkeypatch.setattr(file_service, "_MAX_IMAGE_PIXELS", 1000)
    resp = await client.post(
        "/api/v1/files/upload/image",
        headers=user_headers,
        files={"file": ("bomb.png", PNG_BYTES, "image/png")},
    )
    body = resp.json()
    assert body["code"] == 1001
    assert "图片尺寸或内容无效" in body["message"]


async def test_upload_image_does_not_inflate_small_file(client, user_headers, fake_storage):
    """小图转 WebP 体积不降时保留原图（不做负优化），尺寸保持不变。"""
    small_png = _png_bytes(800, 600)
    resp = await client.post(
        "/api/v1/files/upload/image",
        headers=user_headers,
        files={"file": ("small.png", small_png, "image/png")},
    )
    assert resp.json()["code"] == 0, resp.text
    read = await client.get(resp.json()["data"]["url"])
    assert len(read.content) <= len(small_png)
    assert _image_size(read.content) == (800, 600)


async def test_upload_site_logo_requires_admin(client, user_headers):
    resp = await client.post(
        "/api/v1/files/upload/site-logo",
        headers=user_headers,
        files={"file": ("a.png", PNG_BYTES, "image/png")},
    )
    assert resp.status_code == 403, resp.text


async def test_upload_site_logo_requires_auth(client: httpx.AsyncClient):
    resp = await client.post(
        "/api/v1/files/upload/site-logo",
        files={"file": ("a.png", PNG_BYTES, "image/png")},
    )
    assert resp.status_code == 401, resp.text


async def test_upload_site_logo_success_and_read_back(client, admin_headers, fake_storage):
    resp = await client.post(
        "/api/v1/files/upload/site-logo",
        headers=admin_headers,
        files={"file": ("a.png", PNG_BYTES, "image/png")},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["code"] == 0
    data = body["data"]
    assert data["url"].startswith("/api/v1/files/site/logo/")
    assert data["content_type"] in {"image/webp", "image/png"}
    assert data["size"] > 0

    # site/logo/ 前缀经公开读取白名单可读回
    read = await client.get(data["url"])
    assert read.status_code == 200
    assert read.headers["content-type"] == data["content_type"]
    assert _image_size(read.content) == (64, 32)


async def test_upload_site_logo_rejects_non_image(client, admin_headers):
    resp = await client.post(
        "/api/v1/files/upload/site-logo",
        headers=admin_headers,
        files={"file": ("a.txt", b"hello", "text/plain")},
    )
    body = resp.json()
    assert body["code"] == 1001
    assert "JPG" in body["message"]


async def test_upload_avatar_store_full_site_url_and_read_back(client, user_headers, fake_storage):
    """用户头像：上传返回站内完整 URL，直接存库并可原样读回（与团队/比赛头像同构）。"""
    resp = await client.post(
        "/api/v1/files/upload/avatar",
        headers=user_headers,
        files={"file": ("a.png", PNG_BYTES, "image/png")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["url"].startswith("/api/v1/files/users/")
    assert "/avatar/" in data["url"]

    # 前端直接使用上传返回的 url 存库（docs/contracts.md §4）
    upd = await client.put(
        "/api/v1/users/me",
        headers=user_headers,
        json={"nickname": "普通用户", "avatar_url": data["url"]},
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["data"]["avatar_url"] == data["url"]

    # 存储的完整 URL 可原样读回（内容为转码后的图片，尺寸不变）
    read = await client.get(data["url"])
    assert read.status_code == 200
    assert read.headers["content-type"] == data["content_type"]
    assert _image_size(read.content) == (64, 32)


async def test_upload_avatar_rate_limited(client, user_headers, fake_storage):
    """上传频控（docs/architecture.md §5）：头像每用户窗口内 ≤10 次，超次 4002；图片配额相互独立。"""
    for i in range(10):
        resp = await client.post(
            "/api/v1/files/upload/avatar",
            headers=user_headers,
            files={"file": (f"a{i}.png", PNG_BYTES, "image/png")},
        )
        assert resp.json()["code"] == 0, resp.text
    resp = await client.post(
        "/api/v1/files/upload/avatar",
        headers=user_headers,
        files={"file": ("a11.png", PNG_BYTES, "image/png")},
    )
    body = resp.json()
    assert body["code"] == 4002
    assert resp.status_code == 429
    # 图片配额独立：头像超频不影响图片上传
    resp = await client.post(
        "/api/v1/files/upload/image",
        headers=user_headers,
        files={"file": ("b.png", PNG_BYTES, "image/png")},
    )
    assert resp.json()["code"] == 0


async def test_invalid_upload_not_consuming_quota(client, user_headers, fake_storage):
    """类型/大小校验失败的请求不消耗配额（配额只计将写入存储的请求）。"""
    for _ in range(12):
        resp = await client.post(
            "/api/v1/files/upload/avatar",
            headers=user_headers,
            files={"file": ("a.txt", b"hello", "text/plain")},
        )
        assert resp.json()["code"] == 1001
    resp = await client.post(
        "/api/v1/files/upload/avatar",
        headers=user_headers,
        files={"file": ("ok.png", PNG_BYTES, "image/png")},
    )
    assert resp.json()["code"] == 0


async def test_avatar_replacement_does_not_delete_storage_objects(client, user_headers, fake_storage):
    """更换和解绑头像只更新引用；旧的本地文件不由业务请求删除。"""
    urls = []
    for i in range(2):
        resp = await client.post(
            "/api/v1/files/upload/avatar",
            headers=user_headers,
            files={"file": (f"a{i}.png", PNG_BYTES, "image/png")},
        )
        url = resp.json()["data"]["url"]
        urls.append(url)
        upd = await client.put(
            "/api/v1/users/me", headers=user_headers, json={"avatar_url": url}
        )
        assert upd.json()["code"] == 0, upd.text
    key0 = urls[0].removeprefix("/api/v1/files/")
    key1 = urls[1].removeprefix("/api/v1/files/")
    assert key0 in fake_storage.store  # 旧头像仍可被其他内容引用
    assert key1 in fake_storage.store      # 当前头像保留
    # 外链旧值不触发删除（外链对象本就不在站内存储）
    resp = await client.put(
        "/api/v1/users/me",
        headers=user_headers,
        json={"avatar_url": "https://example.com/x.png"},
    )
    assert resp.json()["code"] == 0
    assert key1 in fake_storage.store  # 换成外链也不删除本地对象

async def test_thumb_generated_cached_and_reused(client, user_headers, fake_storage):
    """?w= 缩略图：首次等比生成 WebP 并写回对象存储，第二次直接命中缩略图。"""
    png = _png_bytes(800, 600)
    resp = await client.post(
        "/api/v1/files/upload/image",
        headers=user_headers,
        files={"file": ("a.png", png, "image/png")},
    )
    assert resp.json()["code"] == 0, resp.text
    url = resp.json()["data"]["url"]
    key = url.removeprefix("/api/v1/files/")

    read = await client.get(url, params={"w": 96})
    assert read.status_code == 200, read.text
    assert read.headers["content-type"].startswith("image/webp")
    assert _image_size(read.content) == (96, 72)
    assert f"{key}@w96.webp" in fake_storage.store
    assert "etag" in read.headers

    # 第二次请求命中派生对象（尺寸与内容一致，且复用同一 ETag）
    again = await client.get(url, params={"w": 96})
    assert again.status_code == 200
    assert again.content == read.content
    assert again.headers["etag"] == read.headers["etag"]


async def test_thumb_rejects_unknown_width(client, user_headers, fake_storage):
    """缩略宽度只接受固定档位，避免任意 w 生成无限派生对象。"""
    resp = await client.post(
        "/api/v1/files/upload/image",
        headers=user_headers,
        files={"file": ("a.png", PNG_BYTES, "image/png")},
    )
    url = resp.json()["data"]["url"]
    bad = await client.get(url, params={"w": 100})
    assert bad.status_code == 400
    assert bad.json()["code"] == 1001


async def test_thumb_keeps_gif_original(client, user_headers, fake_storage):
    """GIF 不做缩略（动图逐帧重采样易破坏语义），原样返回。"""
    gif = _gif_bytes(64, 32)
    resp = await client.post(
        "/api/v1/files/upload/image",
        headers=user_headers,
        files={"file": ("a.gif", gif, "image/gif")},
    )
    assert resp.json()["code"] == 0, resp.text
    url = resp.json()["data"]["url"]
    read = await client.get(url, params={"w": 96})
    assert read.status_code == 200
    assert read.headers["content-type"].startswith("image/gif")
    assert read.content == gif
    assert f"{url.removeprefix('/api/v1/files/')}@w96.webp" not in fake_storage.store
