"""Pure unit tests for Polygon / Kattis-ICPC package adapters (no DB)."""
from __future__ import annotations

import base64
import io
import json
import zipfile
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.problem.formats.archive import SafeArchive, detect_format
from app.services.problem.formats.base import (
    MAX_ARCHIVE_BYTES,
    ExportItem,
    PackageError,
    PackageFormat,
)
from app.services.problem.formats.exporters import build_icpc_package, build_polygon_package
from app.services.problem.formats.icpc import parse_icpc
from app.services.problem.formats.loj import is_loj_fps_xml, normalize_loj_item
from app.services.problem.formats.polygon import parse_polygon
from app.services.problem.formats.statement import sanitize_html, split_statement_sections
from app.services.problem.importer import FpsItem, convert_import_images

pytestmark = pytest.mark.no_db


def _zip(files: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


def _polygon_files(*, interactive: bool = False) -> dict[str, bytes | str]:
    problem_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<problem revision="3" short-name="aplusb">'
        '<names><name language="English" value="A+B Problem"/></names>'
        '<statements><statement path="statements/english/problem.html" '
        'type="text/html" language="English"/></statements>'
        '<judging><testset name="tests">'
        '<time-limit>1500</time-limit>'
        '<memory-limit>268435456</memory-limit>'
        '<input-path-pattern>tests/%d</input-path-pattern>'
        '<answer-path-pattern>tests/%d.a</answer-path-pattern>'
        '<tests><test method="manual" sample="true"/><test method="manual"/></tests>'
        '</testset></judging>'
        '<assets>'
        '<checker type="testlib"><source path="checker/checker.cpp" language="cpp"/></checker>'
        '<solutions><solution tag="main" language="cpp">'
        '<source path="solutions/main.cpp"/></solution></solutions>'
        + ('<interactor><source path="interactor.cpp" language="cpp"/></interactor>' if interactive else '')
        + '</assets></problem>'
    )
    props = {
        "legend": "<p>求两个整数之和。</p><table><tr><td>注意</td></tr></table>",
        "input": "<p>两个整数。</p>",
        "output": "<p>一个整数。</p>",
        "notes": "<p>样例解释。</p>",
        "tutorial": "<p>直接相加即可。</p>",
        "sampleTests": [{"inputFile": "example.1", "outputFile": "example.1.a"}],
        "tags": ["math"],
    }
    return {
        "pkg/problem.xml": problem_xml,
        "pkg/statements/english/problem-properties.json": json.dumps(props),
        "pkg/statements/english/problem.html": "<h2>Input</h2><p>two ints</p>",
        "pkg/statements/english/example.1": "1 2\n",
        "pkg/statements/english/example.1.a": "3\n",
        "pkg/tests/1": "1 2\n",
        "pkg/tests/1.a": "3\n",
        "pkg/tests/2": "2 3\n",
        "pkg/tests/2.a": "5\n",
        "pkg/checker/checker.cpp": "int main(){return 0;}",
        "pkg/solutions/main.cpp": "int main(){return 0;}",
    }


def test_detect_format_zip_manifests():
    assert detect_format(_zip(_polygon_files()), "p.zip") == PackageFormat.POLYGON
    icpc = _zip({
        "p/problem.yaml": "problem_format_version: 2025-09\nname: Test\n",
        "p/data/secret/1.in": "1",
        "p/data/secret/1.ans": "1",
    })
    assert detect_format(icpc, "p.zip") == PackageFormat.ICPC
    assert detect_format(b"<fps><item><title>x</title></item></fps>", "x.xml") == PackageFormat.FPS
    assert detect_format(b"not a package", "x.txt") is None


def test_parse_polygon_maps_fields_and_limits():
    archive = SafeArchive(_zip(_polygon_files()), "p.zip")
    parsed = parse_polygon(archive, "pkg")
    assert parsed.title == "A+B Problem"
    assert parsed.time_limit_ms == 1500
    assert parsed.memory_limit_mb == 256  # Polygon stores memory in bytes
    assert "<table>" in parsed.description
    assert parsed.input_description == "<p>两个整数。</p>"
    assert parsed.samples[0].input == b"1 2\n"
    assert parsed.samples[0].expected_output == b"3\n"
    assert len(parsed.tests) == 2
    assert parsed.has_spj and parsed.spj_code.startswith("int main")
    assert parsed.solutions[0].language == "cpp"
    assert parsed.tags == ["math"]
    assert parsed.source_format == PackageFormat.POLYGON


def test_parse_polygon_interactive_is_unsupported():
    parsed = parse_polygon(SafeArchive(_zip(_polygon_files(interactive=True)), "p.zip"), "pkg")
    assert parsed.unsupported_reasons


def test_parse_icpc_2025_markdown_and_data():
    package = _zip({
        "p/problem.yaml": (
            "problem_format_version: 2025-09\n"
            "name:\n  en: Sum\n"
            "type: pass-fail\n"
            "source: ICPC Test\n"
            "keywords: [math, implementation]\n"
            "limits:\n  time_limit: 2.5\n  memory: 512\n"
        ),
        "p/statement/problem.en.md": "# Sum\n\n## Input\n\nTwo ints\n\n## Output\n\nSum\n",
        "p/data/sample/01.in": "1 2\n",
        "p/data/sample/01.ans": "3\n",
        "p/data/secret/01.in": "2 3\n",
        "p/data/secret/01.ans": "5\n",
        "p/submissions/accepted/main.cpp": "int main(){}",
    })
    parsed = parse_icpc(SafeArchive(package, "p.zip"), "p")
    assert parsed.title == "Sum"
    assert parsed.time_limit_ms == 2500
    assert parsed.memory_limit_mb == 512
    assert parsed.input_description == "Two ints"
    assert len(parsed.samples) == 1
    assert len(parsed.tests) == 2  # sample + secret by default
    assert parsed.solutions[0].language == "cpp"
    assert parsed.tags == ["math", "implementation"]


def test_parse_icpc_legacy_tex_and_unsupported_scoring():
    package = _zip({
        "p/problem.yaml": (
            "problem_format_version: legacy-icpc\n"
            "name: Legacy Sum\n"
            "type: scoring\n"
            "limits:\n  memory: 256\n"
        ),
        "p/problem_statement/problem.en.tex": (
            "\\problemname{Legacy Sum}\n\\begin{document}\n"
            "\\section*{Input}\nTwo ints\n\\section*{Output}\nSum\n\\end{document}"
        ),
        "p/data/secret/01.in": "1\n",
        "p/data/secret/01.ans": "1\n",
    })
    parsed = parse_icpc(SafeArchive(package, "p.zip"), "p")
    assert parsed.title == "Legacy Sum"
    assert parsed.time_limit_ms == 1000  # legacy has no absolute time limit
    assert parsed.unsupported_reasons


def test_sanitize_html_removes_scripts_and_dangerous_attrs():
    cleaned = sanitize_html('<p onclick="x">ok</p><script>alert(1)</script><img src="x" onerror="y">')
    assert "<script" not in cleaned
    assert "onclick" not in cleaned
    assert "onerror" not in cleaned
    assert "<p>ok</p>" in cleaned


def test_split_statement_sections():
    sections = split_statement_sections(
        "# Title\n\nLegend\n\n## Input\n\nA\n\n## Output\n\nB\n\n## Note\n\nC",
        title="Title",
    )
    assert sections.description.startswith("Legend")
    assert sections.input_description == "A"
    assert sections.output_description == "B"
    assert sections.note == "C"


def _export_item() -> ExportItem:
    return ExportItem(
        problem_id=uuid4(),
        title="Export Test",
        time_limit_ms=1000,
        memory_limit_mb=256,
        description="Find <b>sum</b>.",
        input_description="Two ints",
        output_description="Sum",
        note="Note",
        background="Contest",
        solution="```cpp\nint main(){}\n```",
        samples=[{"input": "1 2", "output": "3"}],
        tests=[{"name": "1", "input": b"1 2\n", "expected_output": b"3\n"}],
        spj_code=None,
        tags=["math"],
    )


def test_polygon_export_reimport_roundtrip():
    item = _export_item()
    payload = build_polygon_package(item)
    archive = SafeArchive(payload, "polygon.zip")
    parsed = parse_polygon(archive, archive.roots_for("problem.xml")[0])
    assert parsed.title == item.title
    assert parsed.time_limit_ms == item.time_limit_ms
    assert parsed.memory_limit_mb == item.memory_limit_mb
    assert len(parsed.tests) == 1
    assert parsed.samples[0].input == b"1 2"
    assert parsed.solutions[0].code == "int main(){}"


def test_icpc_export_reimport_roundtrip():
    item = _export_item()
    payload = build_icpc_package(item)
    archive = SafeArchive(payload, "icpc.zip")
    parsed = parse_icpc(archive, archive.roots_for("problem.yaml")[0])
    assert parsed.title == item.title
    assert parsed.time_limit_ms == item.time_limit_ms
    assert parsed.memory_limit_mb == item.memory_limit_mb
    assert len(parsed.tests) == 1
    assert parsed.solutions[0].code == "int main(){}"


def test_safe_archive_rejects_path_traversal():
    with pytest.raises(PackageError):
        SafeArchive(_zip({"../evil.xml": "x"}), "evil.zip")


def test_safe_archive_rejects_oversized_archive(monkeypatch):
    monkeypatch.setattr(
        "app.services.problem.formats.archive.MAX_ARCHIVE_BYTES", 8,
    )
    with pytest.raises(PackageError):
        SafeArchive(b"PK" + b"x" * 20, "big.zip")
    assert MAX_ARCHIVE_BYTES > 8


class _FakeStorage:
    def __init__(self) -> None:
        self.store: dict[str, tuple[bytes, str]] = {}

    async def put_bytes(self, key: str, content: bytes, content_type: str):
        self.store[key] = (content, content_type)
        return SimpleNamespace(object_key=key)


@pytest.mark.asyncio
async def test_convert_import_images_handles_markdown_and_html():
    storage = _FakeStorage()
    payload = base64.b64encode(b"fake-png-bytes").decode()
    text = (
        f"![md](data:image/png;base64,{payload}) "
        f"<img src='data:image/png;base64,{payload}'> "
        f"![svg](data:image/svg+xml;base64,{base64.b64encode(b'<svg/>').decode()})"
    )
    converted, keys = await convert_import_images(
        storage, uuid4(), {"description": text},
    )
    assert len(keys) == 1  # same payload cached across Markdown and HTML
    key = keys[0]
    assert f"![](/api/v1/files/{key})" in converted["description"]
    assert f"<img src='/api/v1/files/{key}'>" in converted["description"]
    assert "（图片无法迁移" in converted["description"]
    assert "base64," not in converted["description"]


def _loj_item() -> FpsItem:
    html = (
        '<div class="ui bottom attached segment font-content"><div style="position: relative; overflow: hidden; ">'
        '<p>题目描述文本</p></div></div>'
        '<div class="row"><div class="column"><h4 class="ui top attached block header">输入格式</h4>'
        '<div class="ui bottom attached segment font-content"><div><p>两个整数</p></div></div></div></div>'
        '<div class="row"><div class="column"><h4 class="ui top attached block header">输出格式</h4>'
        '<div class="ui bottom attached segment font-content"><div><p>一个整数</p></div></div></div></div>'
        '<div class="row"><div class="column"><h4 class="ui top attached block header">样例</h4>'
        '<div class="ui bottom attached segment font-content"><div>'
        '<h4>样例输入1</h4><div class="ui existing segment"><pre><code class="lang-plain">1 2</code></pre></div>'
        '<h4>样例输出1</h4><div class="ui existing segment"><pre><code class="lang-plain">3</code></pre></div>'
        '</div></div></div></div>'
        '<div class="row"><div class="column"><h4 class="ui top attached block header">数据范围与提示</h4>'
        '<div class="ui bottom attached segment font-content"><div><p>1 &lt;= N</p></div></div></div></div>'
    )
    return FpsItem(
        title="LOJ 测试题", time_limit_ms=1000, memory_limit_mb=256,
        description=html, input_description="", output_description="", hint="",
        source="", has_spj=False, spj_code="", difficulty=None,
        samples=[], tests=[], solutions=[], tags=[],
    )


def test_loj_fps_normalizer_splits_sections_and_samples():
    item = _loj_item()
    assert is_loj_fps_xml(f"<fps><item><description><![CDATA[{item.description}]]></description></item></fps>".encode())
    parsed = normalize_loj_item(item)
    assert parsed.title == "LOJ 测试题"
    assert "题目描述文本" in parsed.description
    assert "两个整数" in parsed.input_description
    assert "一个整数" in parsed.output_description
    assert "1 &lt;= N" in parsed.hint
    assert len(parsed.samples) == 1
    assert parsed.samples[0].input == b"1 2"
    assert parsed.samples[0].expected_output == b"3"
    assert parsed.source_format == PackageFormat.LOJ
