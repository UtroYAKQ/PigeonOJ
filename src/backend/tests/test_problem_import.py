"""FPS 题库一键导入端点测试（POST /admin/problems/import，docs/contracts.md §7）。"""
from __future__ import annotations

import io
import uuid as uuid_mod
import zipfile
from datetime import datetime, timezone
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import pytest
from sqlalchemy import select

from app.models.problem import Problem, ProblemTag, ProblemTagRelation, TestCase
from app.models.user import User
from app.core.database import SessionLocal
from app.repositories.tag import TagRepository
from app.services.problem import importer as problem_import


def _fps_xml(items: list[str]) -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"<fps>{''.join(items)}</fps>"
    ).encode("utf-8")


def _fps_item(
    title: str,
    *,
    tests: int = 2,
    spj_code: str | None = None,
    tags: list[str] | None = None,
    description: str = "求 A+B",
) -> str:
    test_xml = "".join(
        f"<test_input name='case{i + 1}.in'><![CDATA[{i + 1} 2]]>"
        f"</test_input><test_output name='case{i + 1}.out'><![CDATA[{i + 3}]]></test_output>"
        for i in range(tests)
    )
    spj_xml = f"<spj><![CDATA[{escape(spj_code)}]]></spj>" if spj_code is not None else ""
    tags_xml = "".join(f"<tag>{escape(tag)}</tag>" for tag in (tags or []))
    return (
        "<item>"
        f"<title>{title}</title>"
        f"{tags_xml}"
        "<time_limit unit='s'>1</time_limit>"
        "<memory_limit unit='mb'>256</memory_limit>"
        f"<description><![CDATA[{description}]]></description>"
        f"{test_xml}"
        f"{spj_xml}"
        "</item>"
    )


def _zip_bytes(xml: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("problems/fps.xml", xml)
    return buf.getvalue()


@pytest.mark.no_db
def test_extract_zip_xmls_normal_zip_still_extracts():
    """正常 ZIP 仍按 .xml/.fps 过滤并保留 cp437 路径，单条内容原样返回。"""
    xml = _fps_xml([_fps_item("正常 ZIP 题")])
    entries = problem_import.read_archive(_zip_bytes(xml), "fps.zip")
    assert entries == [("fps.zip/problems/fps.xml", xml)]
    assert [item.title for item in problem_import.parse_fps(entries[0][1])] == ["正常 ZIP 题"]


@pytest.mark.no_db
def test_extract_zip_xmls_rejects_single_xml_over_limit(monkeypatch):
    """单 XML 解压后超 64MB（测试中小常量模拟）→ FpsError。"""
    monkeypatch.setattr(problem_import, "MAX_XML_BYTES", 8)
    with pytest.raises(problem_import.FpsError):
        problem_import.extract_zip_xmls(_zip_bytes(b"<fps>12345</fps>"), "bomb.zip")


@pytest.mark.no_db
def test_extract_zip_xmls_rejects_cumulative_limit(monkeypatch):
    """多条 XML 累计解压超限（小常量模拟）→ FpsError，逐条读取不批量展开。"""
    monkeypatch.setattr(problem_import, "MAX_EXTRACTED_BYTES", 8)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("a.xml", "<fps>1</fps>")
        zf.writestr("b.xml", "<fps>2</fps>")
    with pytest.raises(problem_import.FpsError):
        problem_import.extract_zip_xmls(buf.getvalue(), "bomb.zip")


@pytest.mark.no_db
def test_parse_tags_flat_and_nested():
    """item 下 <tag> 与 <tags><tag> 均识别：去空白、去重、空值剔除。"""
    xml = _fps_xml([
        "<item><title>标签解析</title>"
        "<description><![CDATA[题面]]></description>"
        "<tag>图论</tag><tag> 图论 </tag>"
        "<tags><tag>DP</tag><tag></tag></tags>"
        "</item>",
    ])
    assert problem_import.parse_fps(xml)[0].tags == ["图论", "DP"]


async def _tag_names_for(problem_id: str) -> list[str]:
    async with SessionLocal() as db:
        return await TagRepository(db).tag_names(uuid_mod.UUID(problem_id))


async def _problem_by_title(title: str) -> Problem | None:
    async with SessionLocal() as db:
        return (
            await db.execute(select(Problem).where(Problem.title == title))
        ).scalar_one_or_none()


@pytest.mark.asyncio
async def test_import_zip_creates_published_and_draft(client, admin_headers, fake_storage):
    """有测试点 → published（回填 verified_at）；无测试点 → draft；逐题返回结果。"""
    xml = _fps_xml([_fps_item("FPS 加法"), _fps_item("FPS 无点题", tests=0)])
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("fps.zip", _zip_bytes(xml), "application/zip")},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    data = resp.json()["data"]

    assert data["total_parsed"] == 2
    assert data["imported"] == 2
    assert data["truncated"] is False
    by_title = {item["title"]: item for item in data["results"]}
    assert by_title["FPS 加法"]["status"] == "published"
    pid = by_title["FPS 加法"]["problem_id"]
    assert by_title["FPS 无点题"]["status"] == "draft"

    row = await _problem_by_title("FPS 加法")
    assert row is not None and str(row.id) == pid
    assert len(row.active_case_ids) == 2  # 1 组内嵌 + 2 组 test_input/test_output 对
    assert row.status == "published" and row.verified_at is not None
    assert row.visibility == "public"
    assert row.owner_id is not None
    # imported published 是「已验题」状态：samples_updated_at 不得晚于 verified_at
    #（否则测 needs_reverification 误判「需重新验题」，见 problem.py needs_reverification）
    assert row.samples_updated_at <= row.verified_at
    # 测试点内容已落对象存储
    assert any(key.startswith(f"problems/{row.id}/cases/") for key in fake_storage.store)

    draft = await _problem_by_title("FPS 无点题")
    assert draft is not None and draft.status == "draft"


@pytest.mark.asyncio
async def test_import_private_applies_to_every_new_problem(
    client, admin_headers, user_headers, fake_storage,
):
    xml = _fps_xml([_fps_item("私有导入发布题"), _fps_item("私有导入草稿题", tests=0)])
    resp = await client.post(
        "/api/v1/admin/problems/import?visibility=private",
        files={"file": ("fps.zip", _zip_bytes(xml), "application/zip")},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    items = resp.json()["data"]["results"]
    assert [(item["title"], item["status"]) for item in items] == [
        ("私有导入发布题", "published"), ("私有导入草稿题", "draft"),
    ]
    for item in items:
        path = f"/api/v1/problems/{item['problem_id']}"
        owner_view = await client.get(path, headers=admin_headers)
        assert owner_view.json()["data"]["visibility"] == "private"
        public_view = await client.get(path, headers=user_headers)
        assert public_view.json()["code"] == 2003

    duplicate = await client.post(
        "/api/v1/admin/problems/import?visibility=public",
        files={"file": ("fps.zip", _zip_bytes(xml), "application/zip")},
        headers=admin_headers,
    )
    assert [item["status"] for item in duplicate.json()["data"]["results"]] == [
        "duplicate", "duplicate",
    ]
    assert (await _problem_by_title("私有导入发布题")).visibility == "private"


@pytest.mark.asyncio
async def test_import_rejects_unsupported_visibility(client, admin_headers):
    resp = await client.post(
        "/api/v1/admin/problems/import?visibility=org_visible",
        files={"file": ("fps.xml", _fps_xml([_fps_item("无效可见性导入")]), "text/xml")},
        headers=admin_headers,
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 1001
    assert await _problem_by_title("无效可见性导入") is None


@pytest.mark.asyncio
async def test_import_tags_auto_create_and_restore_archived(client, admin_headers, fake_storage):
    """导入自动关联标签：已有标签复用、未知新建、归档恢复启用。"""
    await client.post("/api/v1/admin/tags", json={"name": "已有标签"}, headers=admin_headers)
    resp = await client.post("/api/v1/admin/tags", json={"name": "归档标签"}, headers=admin_headers)
    archived_id = resp.json()["data"]["id"]
    await client.post(f"/api/v1/admin/tags/{archived_id}/archive", headers=admin_headers)

    xml = _fps_xml([
        _fps_item("FPS 标签题", tags=["已有标签", "新标签", "归档标签", "已有标签"]),
    ])
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("fps.zip", _zip_bytes(xml), "application/zip")},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    pid = next(
        item["problem_id"]
        for item in resp.json()["data"]["results"]
        if item["title"] == "FPS 标签题"
    )
    assert set(await _tag_names_for(pid)) == {"已有标签", "新标签", "归档标签"}

    async with SessionLocal() as db:
        repo = TagRepository(db)
        created = await repo.get_by_name("新标签")
        restored = await repo.get_by_name("归档标签")
        assert created is not None and created.status == "active"
        assert restored is not None and restored.status == "active"


@pytest.mark.asyncio
async def test_import_samples_use_output_field(client, admin_headers, fake_storage):
    """FPS 展示样例落库为 SampleItem 契约（input/output），前端才能展示样例输出。"""
    xml = _fps_xml([
        "<item><title>FPS 样例题</title>"
        "<description><![CDATA[求 A+B]]></description>"
        "<sample_input><![CDATA[1 2]]></sample_input>"
        "<sample_output><![CDATA[3]]></sample_output>"
        "<test_input><![CDATA[1 2]]></test_input>"
        "<test_output><![CDATA[3]]></test_output></item>",
    ])
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("fps.zip", _zip_bytes(xml), "application/zip")},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    row = await _problem_by_title("FPS 样例题")
    assert row is not None
    assert row.samples == [{"input": "1 2", "output": "3"}]


@pytest.mark.asyncio
async def test_import_requires_admin(client, user_headers):
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("fps.zip", b"PK\x03\x04", "application/zip")},
        headers=user_headers,
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_import_rejects_invalid_payload(client, admin_headers):
    """空 XML（非 ZIP 非 fps）→ 1001；ZIP 内无 xml → 1001。"""
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("bad.xml", b"not xml at all", "text/plain")},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", "no xml here")
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("empty.zip", buf.getvalue(), "application/zip")},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001


@pytest.mark.asyncio
async def test_import_rejects_oversized_archive(client, admin_headers, monkeypatch):
    """HTTP 入口只读 max+1 字节即拒绝超限包，错误码 1001 + 现有 i18n 文案。"""
    from app.core.exceptions import PARAM_FORMAT_INVALID

    monkeypatch.setattr(problem_import, "MAX_ARCHIVE_BYTES", 1024 * 1024)
    payload = b"x" * (1024 * 1024 + 1)
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("big.zip", payload, "application/zip")},
        headers=admin_headers,
    )
    body = resp.json()
    assert resp.status_code == 400 and body["code"] == PARAM_FORMAT_INVALID
    assert body["message"] == "压缩包超过 1MB 上限"

    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("big.zip", payload, "application/zip")},
        headers={**admin_headers, "Accept-Language": "en-US"},
    )
    assert resp.json()["message"] == "Archive exceeds 1MB limit"


@pytest.mark.asyncio
async def test_import_duplicate_title_skipped(client, admin_headers, fake_storage):
    xml = _fps_xml([_fps_item("FPS 加法")])
    payload = {"file": ("fps.zip", _zip_bytes(xml), "application/zip")}
    resp = await client.post("/api/v1/admin/problems/import", files=payload, headers=admin_headers)
    assert resp.json()["data"]["imported"] == 1
    resp = await client.post("/api/v1/admin/problems/import", files=payload, headers=admin_headers)
    data = resp.json()["data"]
    assert data["imported"] == 0
    assert data["results"][0]["status"] == "duplicate"


@pytest.mark.asyncio
async def test_same_title_different_statement_imported(client, admin_headers, fake_storage):
    """同名题不再无条件跳过；题面不同则正常导入为新题。"""
    first = {"file": ("first.zip", _zip_bytes(_fps_xml([_fps_item("同名题", description="题面 A")])), "application/zip")}
    resp = await client.post("/api/v1/admin/problems/import", files=first, headers=admin_headers)
    assert resp.json()["data"]["imported"] == 1

    second = {"file": ("second.zip", _zip_bytes(_fps_xml([_fps_item("同名题", description="题面 B")])), "application/zip")}
    resp = await client.post("/api/v1/admin/problems/import", files=second, headers=admin_headers)
    data = resp.json()["data"]
    assert data["imported"] == 1
    assert data["results"][0]["status"] == "published"

    async with SessionLocal() as db:
        rows = (await db.execute(select(Problem).where(Problem.title == "同名题"))).scalars().all()
    assert len(rows) == 2


@pytest.mark.asyncio
async def test_import_spj_checker_imported_active_and_flag_without_source_skipped(
    client, admin_headers, fake_storage,
):
    """<spj> 带源码 → 生效集 + published；仅标记无源码 → skipped_spj。"""
    xml = _fps_xml([
        _fps_item("FPS 特判题", spj_code="int main(){return 0;}"),
        _fps_item("FPS 标记特判", spj_code=""),
    ])
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("fps.zip", _zip_bytes(xml), "application/zip")},
        headers=admin_headers,
    )
    data = resp.json()["data"]
    by_title = {item["title"]: item for item in data["results"]}
    assert by_title["FPS 特判题"]["status"] == "published"
    assert by_title["FPS 标记特判"]["status"] == "skipped_spj"

    row = await _problem_by_title("FPS 特判题")
    assert row is not None
    assert row.status == "published"  # 带 checker 与普通题同语义：有测试点即发布
    assert row.spj_oss_id and row.spj_oss_id in fake_storage.store
    assert row.pending_spj_oss_id is None  # 不再写暂存集
    assert row.verified_at is not None


@pytest.mark.asyncio
async def test_import_no_upper_limit(client, admin_headers, fake_storage):
    """取消题目数上限：压缩包内 25 题全部导入，truncated 为 False。"""
    xml = _fps_xml([_fps_item(f"批量题 {i}") for i in range(25)])
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("fps.zip", _zip_bytes(xml), "application/zip")},
        headers=admin_headers,
    )
    data = resp.json()["data"]
    assert data["total_parsed"] == 25
    assert data["imported"] == 25
    assert data["truncated"] is False


# ---- 导出（GET /admin/problems/{id}/export 与 GET /admin/problems/export） ----


async def _seed_export_problem(
    title: str,
    *,
    with_tests: bool = True,
    with_spj: bool = False,
    fake_storage=None,
    description: str = "求 A+B",
    tags: list[str] | None = None,
) -> tuple[str, str]:
    """种子导出用题目：2 个生效测试点（内容入 fake storage）+ 样例 + 可选生效特判。

    返回 (题目 id, owner id)。
    """
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).limit(1))).scalar_one().id
        spj_key = None
        if with_spj and fake_storage is not None:
            spj_key = f"problems/export-{title}/spj/{uuid_mod.uuid4()}/code"
            fake_storage.store[spj_key] = (b"int main(){return 0;}", "text/x-c++src")
        problem = Problem(
            title=title,
            background="导出测试背景",
            description=description,
            input_description="一行两个整数",
            output_description="一行输出和",
            note="导出提示",
            samples=[{"input": "1 2", "output": "3"}],
            active_case_ids=[],
            case_status="ok" if with_tests else "empty",
            owner_id=uid,
            status="published",
            visibility="public",
            verified_at=datetime.now(timezone.utc),
            spj_oss_id=spj_key,
        )
        db.add(problem)
        await db.flush()
        for name in tags or []:
            tag = ProblemTag(name=name, status="active")
            db.add(tag)
            await db.flush()
            db.add(ProblemTagRelation(problem_id=problem.id, tag_id=tag.id))
        case_ids = []
        for i in range(2 if with_tests else 0):
            in_key = f"problems/{problem.id}/cases/{uuid_mod.uuid4()}/input"
            out_key = f"problems/{problem.id}/cases/{uuid_mod.uuid4()}/output"
            if fake_storage is not None:
                fake_storage.store[in_key] = (f"{i + 1} 2\n".encode(), "text/plain")
                fake_storage.store[out_key] = (f"{i + 3}\n".encode(), "text/plain")
            row = TestCase(
                problem_id=problem.id,
                name=f"case{i + 1}",
                input_oss_id=in_key,
                expected_output_oss_id=out_key,
                sort_order=i + 1,
            )
            db.add(row)
            case_ids.append(row)
        await db.flush()
        problem.active_case_ids = [str(row.id) for row in case_ids]
        await db.commit()
        return str(problem.id), str(uid)


def _parse_items(xml_bytes: bytes) -> list[ET.Element]:
    root = ET.fromstring(xml_bytes)
    assert root.tag == "fps"
    return root.findall("item")


@pytest.mark.asyncio
async def test_export_single_problem_xml(client, admin_headers, fake_storage):
    """单题导出：fps.xml 附件，字段与生效集数据完整（title/limits/样例/测试点/spj）。"""
    pid, _uid = await _seed_export_problem(
        "导出单题", with_spj=True, fake_storage=fake_storage,
    )
    resp = await client.get(f"/api/v1/admin/problems/{pid}/export", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("application/xml")
    assert "attachment" in resp.headers["content-disposition"]
    items = _parse_items(resp.content)
    assert len(items) == 1
    item = items[0]
    assert item.findtext("title") == "导出单题"
    assert item.find("time_limit").get("unit") == "ms"
    assert item.findtext("hint") == "导出提示"
    assert item.findtext("source") == "导出测试背景"
    assert item.findtext("sample_input") == "1 2"
    inputs = item.findall("test_input")
    assert len(inputs) == 2 and inputs[0].get("name") == "case1"
    assert inputs[0].text == "1 2\n"
    assert item.find("spj").text == "int main(){return 0;}"


@pytest.mark.asyncio
async def test_export_includes_tags(client, admin_headers, fake_storage):
    """导出：题目标签写回 <tag>，与导入往返一致。"""
    pid, _uid = await _seed_export_problem(
        "导出标签题", fake_storage=fake_storage, tags=["图论", "DP"],
    )
    resp = await client.get(f"/api/v1/admin/problems/{pid}/export", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    item = _parse_items(resp.content)[0]
    assert {node.text for node in item.findall("tag")} == {"图论", "DP"}


@pytest.mark.asyncio
async def test_export_batch_zip(client, admin_headers, fake_storage):
    """批量导出：ZIP 内含单文件 fps.xml，一题一 item；缺失 id 跳过。"""
    pid_a, _ = await _seed_export_problem("导出批量甲", fake_storage=fake_storage)
    pid_b, _ = await _seed_export_problem(
        "导出批量乙", with_tests=False, fake_storage=fake_storage,
    )
    resp = await client.get(
        f"/api/v1/admin/problems/export?ids={pid_a},{pid_b},{uuid_mod.uuid4()}",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        assert zf.namelist() == ["fps.xml"]
        items = _parse_items(zf.read("fps.xml"))
    assert len(items) == 2
    titles = {item.findtext("title") for item in items}
    assert titles == {"导出批量甲", "导出批量乙"}
    # 无测试点的题只含样例，不含 test_input
    by_title = {item.findtext("title"): item for item in items}
    assert by_title["导出批量甲"].findall("test_input")
    assert not by_title["导出批量乙"].findall("test_input")
    assert by_title["导出批量乙"].findtext("sample_output") == "3"


@pytest.mark.asyncio
async def test_export_guards(client, admin_headers, user_headers, fake_storage):
    """护栏：全部 id 不存在 → 3001；超 20 题 → 1001；ids 非法 → 1001；普通用户 403。"""
    resp = await client.get(
        f"/api/v1/admin/problems/export?ids={uuid_mod.uuid4()}", headers=admin_headers,
    )
    assert resp.json()["code"] == 3001
    ids = ",".join(str(uuid_mod.uuid4()) for _ in range(21))
    resp = await client.get(f"/api/v1/admin/problems/export?ids={ids}", headers=admin_headers)
    assert resp.json()["code"] == 1001
    resp = await client.get(
        "/api/v1/admin/problems/export?ids=not-a-uuid", headers=admin_headers,
    )
    assert resp.json()["code"] == 1001
    resp = await client.get(
        f"/api/v1/admin/problems/{uuid_mod.uuid4()}/export", headers=user_headers,
    )
    assert resp.status_code == 403


# ---- 题面图片双向转换（docs/contracts.md §7.8） ----


@pytest.mark.asyncio
async def test_import_inline_base64_image(client, admin_headers, fake_storage, monkeypatch):
    """导入：Markdown 与 HTML <img> 内嵌图均落 MinIO（导入人 images 空间）；
    超限 / 不支持格式（svg）替换为占位文本。"""
    import base64 as b64mod

    from app.services.problem import importer as problem_import

    monkeypatch.setattr(problem_import, "MAX_INLINE_IMAGE_BYTES", 16)
    png = b64mod.b64encode(b"\x89PNG-fake-img").decode()
    oversize = b64mod.b64encode(b"x" * 32).decode()
    svg = b64mod.b64encode(b"<svg/>").decode()
    desc = (
        "题面 "
        f"![正常图](data:image/png;base64,{png}) "
        f"![超限图](data:image/jpeg;base64,{oversize}) "
        f"![svg](data:image/svg+xml;base64,{svg}) "
        f"<img src='data:image/png;base64,{png}'>"
    )
    xml = _fps_xml([
        "<item><title>插图导入题</title>"
        f"<description><![CDATA[{desc}]]></description>"
        "<test_input><![CDATA[1]]></test_input>"
        "<test_output><![CDATA[2]]></test_output></item>",
    ])
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("fps.zip", _zip_bytes(xml), "application/zip")},
        headers=admin_headers,
    )
    assert resp.json()["data"]["imported"] == 1, resp.text

    row = await _problem_by_title("插图导入题")
    assert row is not None
    hits = [
        (key, value)
        for key, value in fake_storage.store.items()
        if key.startswith("users/") and value[0] == b"\x89PNG-fake-img"
    ]
    assert len(hits) == 1  # Markdown / HTML 共用同一 payload，去重后只入库一次
    (key, (_content, content_type)) = hits[0]
    assert content_type == "image/png"
    assert f"![](/api/v1/files/{key})" in row.description
    assert f"<img src='/api/v1/files/{key}'>" in row.description
    assert row.description.count("（图片无法迁移") == 2  # 超限 jpeg + svg
    assert "base64," not in row.description


@pytest.mark.asyncio
async def test_export_embeds_site_images(client, admin_headers, fake_storage):
    """导出：站内插图 Markdown → `![alt](data:image/...;base64,...)`（自包含）；
    失效引用保留原样。"""
    import base64 as b64mod

    image_key = f"users/seed-owner/images/{'a' * 32}"
    missing_key = f"users/seed-owner/images/{'b' * 32}"
    fake_storage.store[image_key] = (b"img-bytes-123", "image/png")
    desc = (
        f"题面含图 ![示意图](/api/v1/files/{image_key}) "
        f"和失效图 ![](/api/v1/files/{missing_key})"
    )
    pid, _uid = await _seed_export_problem(
        "导出插图题", fake_storage=fake_storage, description=desc,
    )
    resp = await client.get(f"/api/v1/admin/problems/{pid}/export", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    # XML 文本节点经转义，断言须基于解析后的字段值
    desc_out = _parse_items(resp.content)[0].findtext("description") or ""
    assert "![示意图](data:image/png;base64," in desc_out  # alt 保留
    payload = desc_out.split("base64,", 1)[1].split(")", 1)[0]
    assert b64mod.b64decode(payload) == b"img-bytes-123"
    assert missing_key in desc_out  # 对象缺失的引用不动
