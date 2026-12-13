"""Polygon standard package adapter.

A Polygon standard package is a ZIP containing `problem.xml`, a `statements/`
directory, numbered tests, and optionally checker/solutions. See
docs/problem-formats.md for the field mapping contract.
"""
from __future__ import annotations

import json
import re
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET

from app.services.problem.formats.archive import SafeArchive
from app.services.problem.formats.base import (
    MAX_CASE_BYTES,
    MAX_INLINE_IMAGE_BYTES,
    MAX_MANIFEST_BYTES,
    MAX_SAMPLE_BYTES,
    MAX_SOLUTION_BYTES,
    MAX_SPJ_BYTES,
    MAX_STATEMENT_BYTES,
    PackageError,
    PackageFormat,
    ParsedCase,
    ParsedProblem,
    ParsedSolution,
    ParseOptions,
)
from app.services.problem.formats.statement import (
    StatementSections,
    collect_image_refs,
    html_to_markdown,
    latex_to_markdown,
    sanitize_html,
    split_statement_sections,
)

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
_ENGLISH_ALIASES = {"en", "eng", "english"}
_ALLOWED_SOLUTION_TAGS = {"main", "correct", "ok", "accepted"}


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes"}


def _require_positive_int(node: ET.Element | None, name: str) -> int:
    try:
        value = int(float((node.text or "").strip())) if node is not None else 0
    except ValueError as exc:
        raise PackageError(f"problem.xml 的 {name} 无效") from exc
    if value <= 0:
        raise PackageError(f"problem.xml 的 {name} 缺失或非正数")
    return value


def _choose_testset(root: ET.Element, requested: str | None) -> ET.Element:
    judging = root.find("judging")
    if judging is None:
        raise PackageError("problem.xml 缺少 <judging>")
    testsets = judging.findall("testset")
    if not testsets:
        raise PackageError("problem.xml 缺少 <testset>")
    if requested:
        for testset in testsets:
            if testset.get("name") == requested:
                return testset
        raise PackageError(f"problem.xml 找不到 testset: {requested}")
    for testset in testsets:
        if testset.get("name") == "tests":
            return testset
    return testsets[0]


def _format_path(pattern: str, index: int) -> str:
    try:
        return pattern % index
    except (TypeError, ValueError):
        return pattern.replace("%d", str(index))


def _read_case(archive: SafeArchive, path: str, label: str) -> bytes:
    try:
        return archive.read(path, max_bytes=MAX_CASE_BYTES)
    except PackageError as exc:
        raise PackageError(f"测试数据缺失或无效（{label}）: {path}") from exc


def _statement_language_dir(archive: SafeArchive, root: str, language: str) -> str | None:
    statements_root = archive.join(root, "statements") if root else "statements"
    if not archive.is_dir(statements_root):
        return None
    dirs: list[str] = []
    for path in archive.paths_under(statements_root):
        rel = path[len(statements_root) + 1:]
        if "/" not in rel:
            continue
        first = rel.split("/", 1)[0]
        candidate = f"{statements_root}/{first}"
        if candidate not in dirs:
            dirs.append(candidate)
    if not dirs:
        return None
    wanted = language.lower()
    for candidate in dirs:
        name = PurePosixPath(candidate).name.lower()
        if name == wanted or (wanted in _ENGLISH_ALIASES and name in _ENGLISH_ALIASES):
            return candidate
    return dirs[0]


def _parse_sample_notes(notes: str) -> list[str]:
    if not notes:
        return []
    blocks = re.findall(r"%BEGIN(.*?)%END", notes, flags=re.S)
    if not blocks:
        return []
    return [sanitize_html(block.strip()) for block in blocks]


def _statement_from_properties(
    archive: SafeArchive, statement_dir: str, title: str
) -> tuple[StatementSections, str, list[ParsedCase], list[str]]:
    """Read Polygon's structured statement JSON when present."""
    props_path = f"{statement_dir}/problem-properties.json"
    if not archive.exists(props_path):
        return StatementSections("", "", "", ""), "", [], []
    try:
        props = json.loads(archive.read(props_path, max_bytes=MAX_MANIFEST_BYTES))
    except (ValueError, PackageError) as exc:
        raise PackageError(f"problem-properties.json 解析失败: {exc}") from exc
    if not isinstance(props, dict):
        raise PackageError("problem-properties.json 必须是对象")

    def section(name: str) -> str:
        value = props.get(name)
        return sanitize_html(value) if isinstance(value, str) else ""

    sections = StatementSections(
        description=section("legend") or section("statement"),
        input_description=section("input"),
        output_description=section("output"),
        note=section("notes"),
    )
    tutorial = section("tutorial")
    notes = props.get("notes")
    explanations = _parse_sample_notes(notes if isinstance(notes, str) else "")

    samples: list[ParsedCase] = []
    sample_tests = props.get("sampleTests")
    if isinstance(sample_tests, list):
        for idx, item in enumerate(sample_tests[:10]):
            if not isinstance(item, dict):
                continue
            input_file = item.get("inputFile")
            output_file = item.get("outputFile")
            if not isinstance(input_file, str) or not isinstance(output_file, str):
                continue
            input_path = archive.join(statement_dir, input_file)
            output_path = archive.join(statement_dir, output_file)
            in_bytes = _read_case(archive, input_path, f"样例 {idx + 1} 输入")
            out_bytes = _read_case(archive, output_path, f"样例 {idx + 1} 输出")
            if len(in_bytes) > MAX_SAMPLE_BYTES or len(out_bytes) > MAX_SAMPLE_BYTES:
                continue
            samples.append(ParsedCase(
                name=f"sample{idx + 1:02d}",
                input=in_bytes,
                expected_output=out_bytes,
                explanation=explanations[idx] if idx < len(explanations) else "",
            ))
    warnings: list[str] = []
    if isinstance(sample_tests, list) and len(sample_tests) > 10:
        warnings.append("样例超过 10 组，仅导入前 10 组")
    return sections, tutorial, samples, warnings


def _statement_from_files(
    archive: SafeArchive, statement_dir: str, title: str
) -> tuple[StatementSections, str]:
    """Fallback: problem.html / problem.tex."""
    html_path = f"{statement_dir}/problem.html"
    tex_path = f"{statement_dir}/problem.tex"
    if archive.exists(html_path):
        raw = archive.read_text(html_path, max_bytes=MAX_STATEMENT_BYTES)
        markdown = html_to_markdown(raw)
        return split_statement_sections(markdown, title=title), ""
    if archive.exists(tex_path):
        raw = archive.read_text(tex_path, max_bytes=MAX_STATEMENT_BYTES)
        markdown, _name = latex_to_markdown(raw, default_title=title)
        return split_statement_sections(markdown, title=title), ""
    return StatementSections("", "", "", ""), ""


def _collect_assets(
    archive: SafeArchive, statement_dir: str | None, texts: list[str]
) -> dict[str, bytes]:
    assets: dict[str, bytes] = {}
    if not statement_dir:
        return assets
    for text in texts:
        for ref in collect_image_refs(text):
            if ref.lower().startswith(("http://", "https://", "data:", "//", "/api/")):
                continue
            if ref in assets:
                continue
            try:
                path = archive.join(statement_dir, ref.split("#", 1)[0].split("?", 1)[0])
            except PackageError:
                continue
            if not archive.exists(path):
                continue
            if PurePosixPath(path).suffix.lower() not in _IMAGE_SUFFIXES:
                continue
            try:
                content = archive.read(path, max_bytes=MAX_INLINE_IMAGE_BYTES)
            except PackageError:
                continue
            if content:
                assets[ref] = content
    return assets


def parse_polygon(
    archive: SafeArchive, root: str = "", options: ParseOptions | None = None
) -> ParsedProblem:
    """Parse one Polygon package rooted at `root` inside the archive."""
    options = options or ParseOptions()
    manifest = archive.join(root, "problem.xml") if root else "problem.xml"
    raw_xml = archive.read(manifest, max_bytes=MAX_MANIFEST_BYTES)
    if b"<!DOCTYPE" in raw_xml.upper() or b"<!ENTITY" in raw_xml.upper():
        raise PackageError("problem.xml 不允许 DTD / 实体声明")
    try:
        problem = ET.fromstring(raw_xml)
    except ET.ParseError as exc:
        raise PackageError(f"problem.xml 解析失败: {exc}") from exc
    if problem.tag != "problem":
        raise PackageError("problem.xml 根元素不是 <problem>")

    # Title: prefer the configured language, then English, then the first name.
    names = problem.findall("names/name")
    title = ""
    if names:
        wanted = options.language.lower()
        for name_node in names:
            language = (name_node.get("language") or "").lower()
            if language == wanted or (wanted in _ENGLISH_ALIASES and language in _ENGLISH_ALIASES):
                title = name_node.get("value") or (name_node.text or "").strip()
                break
        if not title:
            title = names[0].get("value") or (names[0].text or "").strip()
    title = (title or problem.get("short-name") or "未命名题目").strip()[:255]

    testset = _choose_testset(problem, options.testset)
    time_limit_ms = _require_positive_int(testset.find("time-limit"), "time-limit")
    memory_bytes = _require_positive_int(testset.find("memory-limit"), "memory-limit")
    memory_limit_mb = max(1, min(memory_bytes // (1024 * 1024), 4096))
    input_pattern_node = testset.find("input-path-pattern")
    answer_pattern_node = testset.find("answer-path-pattern")
    if input_pattern_node is None or not (input_pattern_node.text or "").strip():
        raise PackageError("problem.xml 缺少 input-path-pattern")
    if answer_pattern_node is None or not (answer_pattern_node.text or "").strip():
        raise PackageError("problem.xml 缺少 answer-path-pattern")
    input_pattern = input_pattern_node.text.strip()
    answer_pattern = answer_pattern_node.text.strip()

    tests: list[ParsedCase] = []
    sample_flag_cases: list[ParsedCase] = []
    for index, test in enumerate(testset.findall("tests/test"), start=1):
        input_path = archive.join(root, _format_path(input_pattern, index)) if root \
            else _format_path(input_pattern, index)
        answer_path = archive.join(root, _format_path(answer_pattern, index)) if root \
            else _format_path(answer_pattern, index)
        in_bytes = _read_case(archive, input_path, f"测试点 {index}")
        out_bytes = _read_case(archive, answer_path, f"测试点 {index}")
        name = (test.get("description") or f"{index:03d}")[:64]
        case = ParsedCase(name=name, input=in_bytes, expected_output=out_bytes)
        tests.append(case)
        if _truthy(test.get("sample")) and len(in_bytes) <= MAX_SAMPLE_BYTES \
                and len(out_bytes) <= MAX_SAMPLE_BYTES:
            sample_flag_cases.append(ParsedCase(
                name=f"sample{len(sample_flag_cases) + 1:02d}",
                input=in_bytes,
                expected_output=out_bytes,
            ))

    statement_dir = _statement_language_dir(archive, root, options.language)
    sections = StatementSections("", "", "", "")
    tutorial = ""
    sample_from_json: list[ParsedCase] = []
    warnings: list[str] = []
    if statement_dir:
        sections, tutorial, sample_from_json, prop_warnings = _statement_from_properties(
            archive, statement_dir, title
        )
        warnings.extend(prop_warnings)
        if not (sections.description or sections.input_description or sections.output_description):
            sections, _ = _statement_from_files(archive, statement_dir, title)
    samples = (sample_from_json or sample_flag_cases)[:10]
    if len(samples) > 10:
        samples = samples[:10]

    # Interactive problems cannot be judged by PigeonOJ.
    unsupported: list[str] = []
    interactor = problem.find("assets/interactor")
    if interactor is not None:
        unsupported.append("Polygon interactive problems (assets/interactor) are not supported")
    props_path = f"{statement_dir}/problem-properties.json" if statement_dir else ""
    if props_path and archive.exists(props_path):
        try:
            props = json.loads(archive.read(props_path, max_bytes=MAX_MANIFEST_BYTES))
            interaction = props.get("interaction") if isinstance(props, dict) else None
            if isinstance(interaction, str) and interaction.strip():
                unsupported.append("Interactive statements are not supported")
        except (ValueError, PackageError):
            pass

    # Checker: testlib-style C++ source is imported as the active SPJ.
    has_spj = False
    spj_code = ""
    checker = problem.find("assets/checker")
    if checker is None:
        checker = problem.find("checker")
    if checker is not None:
        has_spj = True
        source = checker.find("source")
        source_path = source.get("path") if source is not None else None
        if source_path:
            try:
                source_bytes = archive.read(
                    root and archive.join(root, source_path) or source_path,
                    max_bytes=MAX_SPJ_BYTES,
                )
                spj_code = source_bytes.decode("utf-8", errors="replace")
            except PackageError:
                spj_code = ""
                warnings.append("checker 源码缺失或超过 256KB，导入后将跳过")

    # Solutions: import main/correct as official solution code.
    solutions: list[ParsedSolution] = []
    solution_nodes = problem.findall("assets/solutions/solution")
    if not solution_nodes:
        solution_nodes = problem.findall("solutions/solution")
    for node in solution_nodes:
        tag = (node.get("tag") or "").lower()
        if tag and tag not in _ALLOWED_SOLUTION_TAGS:
            continue
        source = node.find("source")
        path = source.get("path") if source is not None else node.get("path")
        if not path:
            continue
        try:
            code = archive.read(
                root and archive.join(root, path) or path, max_bytes=MAX_SOLUTION_BYTES
            ).decode("utf-8", errors="replace")
        except PackageError:
            warnings.append(f"标程文件缺失: {path}")
            continue
        language = (source.get("language") if source is not None else "") or \
            PurePosixPath(path).suffix.lstrip(".") or "text"
        solutions.append(ParsedSolution(language=language, code=code))

    texts = [
        sections.description, sections.input_description, sections.output_description,
        sections.note, tutorial, spj_code,
        *(sample.explanation for sample in samples),
    ]
    assets = _collect_assets(archive, statement_dir, texts)

    tags: list[str] = []
    for tag_node in problem.findall("tags/tag"):
        value = tag_node.get("value") or (tag_node.text or "").strip()
        if value and value not in tags:
            tags.append(value[:64])
    if props_path and archive.exists(props_path):
        try:
            props = json.loads(archive.read(props_path, max_bytes=MAX_MANIFEST_BYTES))
            raw_tags = props.get("tags") if isinstance(props, dict) else None
            if isinstance(raw_tags, list):
                for value in raw_tags:
                    if isinstance(value, str) and value.strip() and value.strip() not in tags:
                        tags.append(value.strip()[:64])
        except (ValueError, PackageError):
            pass
    tags = tags[:8]
    if problem.find("files/attachments") is not None:
        warnings.append("Polygon attachments 未导入（平台暂无附件模型）")

    return ParsedProblem(
        title=title,
        time_limit_ms=max(1, min(time_limit_ms, 3_600_000)),
        memory_limit_mb=memory_limit_mb,
        description=sections.description or title,
        input_description=sections.input_description or "无",
        output_description=sections.output_description or "无",
        hint=sections.note or "",
        source="",
        has_spj=has_spj,
        spj_code=spj_code,
        difficulty=None,
        samples=samples,
        tests=tests,
        solutions=solutions,
        tags=tags,
        solution_text=tutorial,
        assets=assets,
        warnings=warnings,
        unsupported_reasons=unsupported,
        source_format=PackageFormat.POLYGON,
    )
