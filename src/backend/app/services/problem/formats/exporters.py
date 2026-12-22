"""Package exporters for Polygon and Kattis/ICPC formats."""
from __future__ import annotations

import io
import json
import re
import zipfile
from xml.etree import ElementTree as ET

import yaml

from app.services.problem.formats.base import (
    ExportItem,
    PackageError,
    ParsedSolution,
)
from app.services.problem.formats.statement import (
    markdown_to_html,
    markdown_to_latex,
    replace_image_refs,
)

_FENCE_RE = re.compile(r"```([A-Za-z0-9.+#_-]*)\n(.*?)```", re.S)
_LANGUAGE_EXT = {
    "cpp": "cpp", "cpp17": "cpp", "c++": "cpp", "cc": "cpp",
    "python": "py", "python3": "py", "python3.12": "py", "py": "py",
    "java": "java", "java21": "java",
    "php": "php", "php8.3": "php",
}


def slugify(title: str, problem_id) -> str:
    """Return a safe, short package slug."""
    ascii_part = re.sub(r"[^a-zA-Z0-9_-]+", "-", title).strip("-").lower()
    ascii_part = ascii_part[:32] or "problem"
    return f"{ascii_part}-{str(problem_id)[:8]}"


def extract_solution_code(markdown: str | None) -> ParsedSolution | None:
    """Extract the first fenced code block from problems.solution."""
    if not markdown:
        return None
    for match in _FENCE_RE.finditer(markdown):
        language = (match.group(1) or "").lower()
        if language in {"markdown", "md"}:
            continue
        ext = _LANGUAGE_EXT.get(language)
        if ext is None:
            continue
        return ParsedSolution(language=language, code=match.group(2).strip())
    return None


def _solution_ext(solution: ParsedSolution) -> str:
    return _LANGUAGE_EXT.get(solution.language.lower(), "txt")


def _safe_filename(name: str, fallback: str) -> str:
    value = re.sub(r"[^A-Za-z0-9_.-]+", "_", name or "").strip("._-")
    return (value or fallback)[:60]


def _matches_sample(case: dict, sample: dict) -> bool:
    try:
        case_in = bytes(case["input"]).rstrip()
        case_out = bytes(case["expected_output"]).rstrip()
        sample_in = str(sample.get("input", "")).encode("utf-8").rstrip()
        sample_out = str(sample.get("output", "")).encode("utf-8").rstrip()
        return case_in == sample_in and case_out == sample_out
    except (KeyError, AttributeError):
        return False


def _active_cases_without_samples(item: ExportItem) -> list[dict]:
    samples = [sample for sample in item.samples if isinstance(sample, dict)]
    non_samples = [case for case in item.tests if not any(_matches_sample(case, s) for s in samples)]
    # If every active case matches a display sample, keep them: otherwise the
    # exported package would have no judge data at all.
    return non_samples or list(item.tests)


def _zip_entries(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(entries):
            archive.writestr(path, entries[path])
    return buffer.getvalue()


def _apply_image_files(
    item: ExportItem, fields: dict[str, str], base_dir: str
) -> tuple[dict[str, str], dict[str, bytes]]:
    """Replace site image URLs with package-relative paths and return files."""
    mapping: dict[str, str] = {}
    files: dict[str, bytes] = {}
    for index, (url, (content, content_type)) in enumerate(item.images.items(), start=1):
        suffix = {
            "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif",
            "image/webp": ".webp",
        }.get(content_type, ".img")
        filename = f"image{index}{suffix}"
        mapping[url] = f"{base_dir}/{filename}"
        files[f"{base_dir}/{filename}"] = content
    converted = {
        name: replace_image_refs(value, mapping) if value else value
        for name, value in fields.items()
    }
    return converted, files


def _polygon_xml(item: ExportItem, slug: str, has_checker: bool, has_solution: bool) -> bytes:
    problem = ET.Element("problem", {
        "revision": "1",
        "short-name": slug,
    })
    names = ET.SubElement(problem, "names")
    ET.SubElement(names, "name", {"language": "English", "value": item.title})
    statements = ET.SubElement(problem, "statements")
    ET.SubElement(statements, "statement", {
        "path": "statements/english/problem.tex",
        "type": "application/x-tex",
        "language": "English",
    })
    ET.SubElement(statements, "statement", {
        "path": "statements/english/problem.html",
        "type": "text/html",
        "language": "English",
    })
    judging = ET.SubElement(problem, "judging")
    testset = ET.SubElement(judging, "testset", {"name": "tests"})
    ET.SubElement(testset, "time-limit").text = str(item.time_limit_ms)
    ET.SubElement(testset, "memory-limit").text = str(item.memory_limit_mb * 1024 * 1024)
    ET.SubElement(testset, "input-path-pattern").text = "tests/%d"
    ET.SubElement(testset, "answer-path-pattern").text = "tests/%d.a"
    tests_node = ET.SubElement(testset, "tests")
    for _case in _active_cases_without_samples(item):
        ET.SubElement(tests_node, "test", {"method": "manual"})
    assets = ET.SubElement(problem, "assets")
    if has_checker:
        checker = ET.SubElement(assets, "checker", {"type": "testlib", "name": "checker"})
        ET.SubElement(checker, "source", {"path": "checker/checker.cpp", "language": "cpp"})
    if has_solution:
        solutions = ET.SubElement(assets, "solutions")
        solution = ET.SubElement(solutions, "solution", {"tag": "main", "language": "cpp"})
        ET.SubElement(solution, "source", {"path": "solutions/main.cpp"})
    tags = ET.SubElement(problem, "tags")
    for tag in item.tags:
        ET.SubElement(tags, "tag", {"value": tag})
    return ET.tostring(problem, encoding="utf-8", xml_declaration=True)


def build_polygon_entries(item: ExportItem) -> dict[str, bytes]:
    """Build a Polygon standard package as a path->bytes mapping."""
    slug = slugify(item.title, item.problem_id)
    base = slug
    fields = {
        "legend": item.description,
        "input": item.input_description or "",
        "output": item.output_description or "",
        "notes": item.note or "",
    }
    fields, image_files = _apply_image_files(item, fields, "statements/english")
    entries: dict[str, bytes] = {}
    entries.update(image_files)

    samples = [sample for sample in item.samples if isinstance(sample, dict)]
    sample_entries: list[dict] = []
    for index, sample in enumerate(samples[:10], start=1):
        input_name = f"example.{index}"
        output_name = f"example.{index}.a"
        entries[f"{base}/statements/english/{input_name}"] = str(sample.get("input", "")).encode("utf-8")
        entries[f"{base}/statements/english/{output_name}"] = str(sample.get("output", "")).encode("utf-8")
        sample_entries.append({"inputFile": input_name, "outputFile": output_name})
    explanations = [str(sample.get("explanation", "")) for sample in samples[:10]]
    if any(explanations):
        fields["notes"] = "\n".join(
            f"%BEGIN\n{explanation}\n%END" if explanation else ""
            for explanation in explanations
        )

    problem_properties = {
        **fields,
        "interaction": "",
        "tutorial": "",
        "sampleTests": sample_entries,
    }
    entries[f"{base}/statements/english/problem-properties.json"] = json.dumps(
        problem_properties, ensure_ascii=False, indent=2
    ).encode("utf-8")

    markdown_statement = (
        f"# {item.title}\n\n{item.description}\n\n"
        f"## Input\n\n{item.input_description or ''}\n\n"
        f"## Output\n\n{item.output_description or ''}\n\n"
        f"## Note\n\n{item.note or ''}\n"
    )
    entries[f"{base}/statements/english/problem.html"] = markdown_to_html(markdown_statement).encode("utf-8")
    entries[f"{base}/statements/english/problem.tex"] = markdown_to_latex(markdown_statement).encode("utf-8")

    for index, case in enumerate(_active_cases_without_samples(item), start=1):
        entries[f"{base}/tests/{index}"] = case["input"]
        entries[f"{base}/tests/{index}.a"] = case["expected_output"]

    if item.spj_code:
        entries[f"{base}/checker/checker.cpp"] = item.spj_code.encode("utf-8")

    solution = extract_solution_code(item.solution)
    if solution is not None:
        entries[f"{base}/solutions/main.{_solution_ext(solution)}"] = solution.code.encode("utf-8")

    entries[f"{base}/problem.xml"] = _polygon_xml(
        item, slug, has_checker=bool(item.spj_code), has_solution=solution is not None
    )
    return entries


def build_polygon_package(item: ExportItem) -> bytes:
    return _zip_entries(build_polygon_entries(item))


def _icpc_statement(item: ExportItem, version: str) -> str:
    statement = (
        f"# {item.title}\n\n{item.description}\n\n"
        f"## Input\n\n{item.input_description or ''}\n\n"
        f"## Output\n\n{item.output_description or ''}\n"
    )
    if item.note:
        statement += f"\n## Note\n\n{item.note}\n"
    if version == "legacy-icpc":
        return markdown_to_latex(statement)
    return statement


def build_icpc_entries(item: ExportItem, version: str = "2025-09") -> dict[str, bytes]:
    """Build a Kattis/ICPC problem package as a path->bytes mapping."""
    if version not in {"2025-09", "legacy-icpc"}:
        raise PackageError("不支持的 Kattis/ICPC 版本，仅支持 2025-09 / legacy-icpc")
    slug = slugify(item.title, item.problem_id)
    base = slug
    legacy = version == "legacy-icpc"
    statement_dir = "problem_statement" if legacy else "statement"
    fields = {
        "description": item.description,
        "input_description": item.input_description or "",
        "output_description": item.output_description or "",
        "note": item.note or "",
    }
    fields, image_files = _apply_image_files(item, fields, statement_dir)
    entries: dict[str, bytes] = {}
    entries.update(image_files)
    # Rebuild statement with converted fields (images included).
    statement = (
        f"# {item.title}\n\n{fields['description']}\n\n"
        f"## Input\n\n{fields['input_description']}\n\n"
        f"## Output\n\n{fields['output_description']}\n"
    )
    if fields["note"]:
        statement += f"\n## Note\n\n{fields['note']}\n"
    if legacy:
        statement = markdown_to_latex(statement)
        entries[f"{base}/{statement_dir}/problem.en.tex"] = statement.encode("utf-8")
    else:
        entries[f"{base}/{statement_dir}/problem.en.md"] = statement.encode("utf-8")

    samples = [sample for sample in item.samples if isinstance(sample, dict)]
    for index, sample in enumerate(samples[:10], start=1):
        entries[f"{base}/data/sample/{index:02d}.in"] = str(sample.get("input", "")).encode("utf-8")
        entries[f"{base}/data/sample/{index:02d}.ans"] = str(sample.get("output", "")).encode("utf-8")
    for index, case in enumerate(_active_cases_without_samples(item), start=1):
        entries[f"{base}/data/secret/{index:02d}.in"] = case["input"]
        entries[f"{base}/data/secret/{index:02d}.ans"] = case["expected_output"]

    solution = extract_solution_code(item.solution)
    if solution is None:
        entries[f"{base}/WARNING.txt"] = (
            "导出包缺少 submissions/accepted 标程：problems.solution 中没有可识别的代码块。\n"
            "该包可用于迁移题面 / 测试点，但不是严格可判的 Kattis/ICPC 包。\n"
        ).encode("utf-8")
    else:
        ext = _solution_ext(solution)
        entries[f"{base}/submissions/accepted/main.{ext}"] = solution.code.encode("utf-8")
    entries[f"{base}/input_validators/validator.py"] = (
        "#!/usr/bin/env python3\n"
        "import sys\n\n"
        "sys.stdin.buffer.read()\n"
        "raise SystemExit(42)\n"
    ).encode("utf-8")

    meta: dict = {
        "problem_format_version": version,
        "name": item.title if legacy else {"en": item.title},
        "uuid": str(item.problem_id),
        "source": item.background or "",
        "limits": {
            "memory": item.memory_limit_mb,
            **({"time_limit": item.time_limit_ms / 1000.0} if not legacy else {}),
        },
    }
    if legacy:
        meta["keywords"] = " ".join(item.tags)
    else:
        meta["type"] = "pass-fail"
        meta["keywords"] = item.tags
    meta = {key: value for key, value in meta.items() if value not in ("", [], None)}
    entries[f"{base}/problem.yaml"] = yaml.safe_dump(
        meta, allow_unicode=True, sort_keys=False
    ).encode("utf-8")
    return entries


def build_icpc_package(item: ExportItem, version: str = "2025-09") -> bytes:
    return _zip_entries(build_icpc_entries(item, version))


def build_batch_package(items: list[ExportItem], fmt: str, version: str = "2025-09") -> bytes:
    entries: dict[str, bytes] = {}
    used: set[str] = set()
    for item in items:
        item_entries = build_polygon_entries(item) if fmt == "polygon" else build_icpc_entries(item, version)
        slug = slugify(item.title, item.problem_id)
        if slug in used:
            slug = f"{slug}-{str(item.problem_id)[4:8]}"
        used.add(slug)
        # Entries already use the old slug prefix; rewrite if collision.
        for path, content in item_entries.items():
            if path.startswith(slugify(item.title, item.problem_id) + "/"):
                path = slug + path[len(slugify(item.title, item.problem_id)):]
            entries[path] = content
    return _zip_entries(entries)
