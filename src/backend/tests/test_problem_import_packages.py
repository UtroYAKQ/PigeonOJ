"""API integration tests for Polygon / Kattis-ICPC import/export (requires DB)."""
from __future__ import annotations

import io
import zipfile
from uuid import uuid4

import pytest

from app.services.problem.formats.base import ExportItem
from app.services.problem.formats.exporters import build_icpc_package, build_polygon_package


def _export_item(title: str) -> ExportItem:
    return ExportItem(
        problem_id=uuid4(),
        title=title,
        time_limit_ms=1000,
        memory_limit_mb=256,
        description="Sum two integers.",
        input_description="Two integers.",
        output_description="Their sum.",
        note=None,
        background="Package test",
        solution="```cpp\nint main(){return 0;}\n```",
        samples=[{"input": "1 2", "output": "3"}],
        tests=[{"name": "1", "input": b"1 2\n", "expected_output": b"3\n"}],
        spj_code=None,
        tags=["math"],
    )


@pytest.mark.asyncio
async def test_import_polygon_package(client, admin_headers, fake_storage):
    payload = build_polygon_package(_export_item("API Polygon 题"))
    resp = await client.post(
        "/api/v1/admin/problems/import?format=polygon&visibility=private",
        files={"file": ("polygon.zip", payload, "application/zip")},
        headers=admin_headers,
    )
    body = resp.json()
    assert body["code"] == 0, resp.text
    assert body["data"]["format"] == "polygon"
    item = body["data"]["results"][0]
    assert item["status"] == "published"
    assert item["title"] == "API Polygon 题"
    detail = await client.get(f"/api/v1/problems/{item['problem_id']}", headers=admin_headers)
    assert detail.json()["data"]["visibility"] == "private"


@pytest.mark.asyncio
async def test_import_icpc_package_and_export(client, admin_headers, fake_storage):
    payload = build_icpc_package(_export_item("API ICPC 题"))
    resp = await client.post(
        "/api/v1/admin/problems/import",
        files={"file": ("icpc.zip", payload, "application/zip")},
        headers=admin_headers,
    )
    body = resp.json()
    assert body["code"] == 0, resp.text
    assert body["data"]["format"] == "icpc"
    item = body["data"]["results"][0]
    assert item["status"] == "published"
    pid = item["problem_id"]

    resp = await client.get(
        f"/api/v1/admin/problems/{pid}/export?format=icpc&version=2025-09",
        headers=admin_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("application/zip")
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        assert any(name.endswith("/problem.yaml") for name in zf.namelist())


@pytest.mark.asyncio
async def test_import_rejects_invalid_format(client, admin_headers, fake_storage):
    resp = await client.post(
        "/api/v1/admin/problems/import?format=bad",
        files={"file": ("x.zip", b"PK\x03\x04", "application/zip")},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001

def _loj_xml(title: str) -> bytes:
    html = (
        '<div class="ui bottom attached segment font-content"><div><p>LOJ 描述</p></div></div>'
        '<div class="row"><div class="column"><h4 class="ui top attached block header">输入格式</h4>'
        '<div class="ui bottom attached segment font-content"><div><p>输入两个整数</p></div></div></div></div>'
        '<div class="row"><div class="column"><h4 class="ui top attached block header">输出格式</h4>'
        '<div class="ui bottom attached segment font-content"><div><p>输出和</p></div></div></div></div>'
        '<div class="row"><div class="column"><h4 class="ui top attached block header">样例</h4>'
        '<div class="ui bottom attached segment font-content"><div>'
        '<h4>样例输入1</h4><div><pre><code class="lang-plain">1 2</code></pre></div>'
        '<h4>样例输出1</h4><div><pre><code class="lang-plain">3</code></pre></div>'
        '</div></div></div></div>'
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><fps><item>'
        f'<title>{title}</title><time_limit unit="s">1</time_limit>'
        '<memory_limit unit="mb">256</memory_limit>'
        f'<description><![CDATA[{html}]]></description>'
        '<test_input><![CDATA[1 2]]></test_input><test_output><![CDATA[3]]></test_output>'
        '</item></fps>'
    ).encode()


@pytest.mark.asyncio
async def test_import_loj_fps_normalizes_sections_and_samples(client, admin_headers, fake_storage):
    resp = await client.post(
        "/api/v1/admin/problems/import?format=loj",
        files={"file": ("loj.xml", _loj_xml("LOJ 专用解析"), "application/xml")},
        headers=admin_headers,
    )
    body = resp.json()
    assert body["code"] == 0, resp.text
    assert body["data"]["format"] == "loj"
    pid = body["data"]["results"][0]["problem_id"]
    detail = (await client.get(f"/api/v1/problems/{pid}", headers=admin_headers)).json()["data"]
    assert "输入两个整数" in detail["input_description"]
    assert detail["samples"][0]["input"] == "1 2"
    assert detail["samples"][0]["output"] == "3"
