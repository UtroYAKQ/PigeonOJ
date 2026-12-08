"""LibreOJ FPS adapter.

LibreOJ exports the whole statement as one Semantic-UI HTML fragment inside
`<description>`; `input`/`output`/`sample_input`/`sample_output` are empty.
This adapter splits that HTML into PigeonOJ's structured statement model and
extracts samples from `样例输入N` / `样例输出N` blocks.
"""
from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup, Tag

from app.services.problem.formats.base import (
    PackageFormat,
    ParsedCase,
    ParsedProblem,
)

_INPUT_NAMES = {"输入格式", "输入", "输入描述", "input", "input format"}
_OUTPUT_NAMES = {"输出格式", "输出", "输出描述", "output", "output format"}
_NOTE_NAMES = {
    "数据范围与提示", "提示", "说明", "注意", "样例解释",
    "note", "notes", "hint", "hints", "constraints",
}
_SAMPLE_NAMES = {"样例", "examples", "sample"}
_SAMPLE_IN_RE = re.compile(r"^样例输入\s*(\d+)?$", re.I)
_SAMPLE_OUT_RE = re.compile(r"^样例输出\s*(\d+)?$", re.I)
_WHITESPACE_RE = re.compile(r"\s+")


def is_loj_fps_xml(xml: bytes) -> bool:
    """Detect LibreOJ-style FPS XML by its Semantic-UI section headings."""
    sample = xml[: min(len(xml), 2 * 1024 * 1024)]
    return b"ui top attached block header" in sample or b"ui bottom attached segment font-content" in sample


def _classes(tag: Tag) -> list[str]:
    value = tag.get("class") or []
    return value if isinstance(value, list) else str(value).split()


def _has_classes(tag: Tag, *names: str) -> bool:
    classes = set(_classes(tag))
    return all(name in classes for name in names)


def _heading_text(tag: Tag) -> str:
    return _WHITESPACE_RE.sub(" ", tag.get_text(" ", strip=True)).strip()


def _next_div(heading: Tag) -> Tag | None:
    node = heading.next_sibling
    while node is not None:
        if isinstance(node, Tag):
            if node.name == "div":
                return node
            if node.name in {"h4", "h5"}:
                return None
        node = node.next_sibling
    return None


def _first_description_segment(soup: BeautifulSoup) -> Tag | None:
    for div in soup.find_all("div"):
        if _has_classes(div, "ui", "bottom", "attached", "segment", "font-content"):
            return div
    return None


def _inner_html(tag: Tag | None) -> str:
    return tag.decode_contents().strip() if tag is not None else ""


def _code_text(segment: Tag) -> str:
    code = segment.find("code")
    node = code if code is not None else segment.find("pre")
    if node is None:
        return ""
    return node.get_text("\n").strip("\r\n")


def _extract_samples(sample_segment: Tag | None, warnings: list[str]) -> list[ParsedCase]:
    if sample_segment is None:
        return []
    counters = {"in": 0, "out": 0}
    groups: dict[str, dict[str, str]] = {}
    for heading in sample_segment.find_all(["h4", "h5"]):
        label = _heading_text(heading)
        in_match = _SAMPLE_IN_RE.match(label)
        out_match = _SAMPLE_OUT_RE.match(label)
        if not in_match and not out_match:
            continue
        kind = "in" if in_match else "out"
        index = (in_match or out_match).group(1)
        if not index:
            counters[kind] += 1
            index = str(counters[kind])
        segment = _next_div(heading)
        if segment is None:
            continue
        groups.setdefault(index, {})[kind] = _code_text(segment)

    samples: list[ParsedCase] = []
    for index in sorted(groups, key=lambda value: int(value) if value.isdigit() else value):
        group = groups[index]
        if "in" not in group or "out" not in group:
            continue
        samples.append(ParsedCase(
            name=f"sample{len(samples) + 1:02d}",
            input=group["in"].encode("utf-8"),
            expected_output=group["out"].encode("utf-8"),
        ))
        if len(samples) >= 10:
            break
    if len(groups) > 10:
        warnings.append("样例超过 10 组，仅导入前 10 组")
    return samples


def normalize_loj_item(item: Any) -> ParsedProblem:
    """Convert one parsed FPS item from LibreOJ into the standard model."""
    warnings: list[str] = list(getattr(item, "warnings", []))
    html = item.description or ""
    soup = BeautifulSoup(html, "html.parser")

    description_html = _inner_html(_first_description_segment(soup))
    input_html = ""
    output_html = ""
    note_html = ""
    sample_segment: Tag | None = None

    main_headings = [
        heading for heading in soup.find_all("h4")
        if _has_classes(heading, "ui", "top", "attached", "block", "header")
    ]
    for heading in main_headings:
        name = _heading_text(heading).lower()
        segment = _next_div(heading)
        content = _inner_html(segment)
        if name in _INPUT_NAMES or name.startswith("输入格式"):
            input_html = content
        elif name in _OUTPUT_NAMES or name.startswith("输出格式"):
            output_html = content
        elif name in _NOTE_NAMES or "数据范围" in name or "提示" in name or "说明" in name:
            note_html += content
        elif name in _SAMPLE_NAMES or name.startswith("样例"):
            sample_segment = segment
        elif name and name not in {"题目描述", "问题描述", "description"}:
            note_html += content

    # Fallback: if LibreOJ markup used a different wrapper, keep the original
    # description so no statement content is lost.
    if not description_html:
        description_html = item.description or item.title

    samples = _extract_samples(sample_segment, warnings)
    if not samples and getattr(item, "samples", None):
        samples = [
            ParsedCase(
                name=s.name,
                input=s.input.encode("utf-8") if isinstance(s.input, str) else s.input,
                expected_output=s.expected_output.encode("utf-8")
                if isinstance(s.expected_output, str) else s.expected_output,
            )
            for s in item.samples[:10]
        ]

    return ParsedProblem(
        title=(item.title or "未命名题目")[:255],
        time_limit_ms=item.time_limit_ms,
        memory_limit_mb=item.memory_limit_mb,
        description=description_html or item.title,
        input_description=input_html or item.input_description or "无",
        output_description=output_html or item.output_description or "无",
        hint=note_html or item.hint or "",
        source=item.source or "",
        has_spj=item.has_spj,
        spj_code=item.spj_code,
        difficulty=item.difficulty,
        samples=samples,
        tests=item.tests,
        solutions=item.solutions,
        tags=item.tags,
        solution_text=getattr(item, "solution_text", ""),
        assets={},
        warnings=warnings,
        source_format=PackageFormat.LOJ,
    )


def normalize_loj_items(items: list[Any]) -> list[ParsedProblem]:
    return [normalize_loj_item(item) for item in items]