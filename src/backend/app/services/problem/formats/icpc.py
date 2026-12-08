"""Kattis / ICPC problem package format adapter.

Supports the legacy/legacy-icpc layout (`problem_statement/problem.en.tex`)
and the 2025-09 layout (`statement/problem.en.md`). Scoring, interactive and
custom-output-validator problems cannot be judged by PigeonOJ and are returned
as unsupported items rather than being silently downgraded.
"""
from __future__ import annotations

from pathlib import PurePosixPath

import yaml

from app.services.problem.formats.archive import SafeArchive
from app.services.problem.formats.base import (
    MAX_CASE_BYTES,
    MAX_INLINE_IMAGE_BYTES,
    MAX_MANIFEST_BYTES,
    MAX_SOLUTION_BYTES,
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
    latex_to_markdown,
    split_statement_sections,
)

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
_LANGUAGE_ALIASES = {"en": {"en", "eng", "english"}}
_SUBMISSION_SUFFIXES = {
    ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp",
    ".py": "python3", ".java": "java",
}


def _as_text(value: object, default: str = "") -> str:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    return default


def _pick_language_name(value: object, language: str) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in (language, "en", "eng", "english"):
            found = value.get(key)
            if isinstance(found, str) and found.strip():
                return found.strip()
        for found in value.values():
            if isinstance(found, str) and found.strip():
                return found.strip()
    return ""


def _source_text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        name = value.get("name")
        url = value.get("url")
        if isinstance(name, str) and name.strip():
            return name.strip()
        if isinstance(url, str):
            return url.strip()
    if isinstance(value, list):
        return ", ".join(filter(None, (_as_text(item) for item in value)))
    return ""


def _keywords(value: object) -> list[str]:
    if isinstance(value, list):
        items = [str(item).strip() for item in value]
    elif isinstance(value, str):
        items = value.split()
    else:
        items = []
    out: list[str] = []
    for item in items:
        if item and item not in out:
            out.append(item[:64])
    return out[:8]


def _find_statement_file(archive: SafeArchive, root: str, language: str) -> tuple[str, str] | None:
    """Return (path, suffix) for the preferred statement file."""
    candidates: list[tuple[str, str, str]] = []
    for dirname in ("statement", "problem_statement", ""):
        prefix = archive.join(root, dirname) if root and dirname else dirname if dirname else root
        for path in archive.paths_under(prefix):
            rel = path.rsplit("/", 1)[-1]
            if not rel.startswith("problem."):
                continue
            parts = rel.split(".")
            if len(parts) < 2:
                continue
            suffix = "." + parts[-1].lower()
            if suffix not in {".md", ".tex", ".pdf"}:
                continue
            lang = parts[-2].lower() if len(parts) >= 3 else "en"
            candidates.append((path, suffix, lang))
    if not candidates:
        return None
    wanted = language.lower()
    aliases = _LANGUAGE_ALIASES.get(wanted, {wanted})
    for path, suffix, lang in candidates:
        if lang in aliases:
            return path, suffix
    # Prefer Markdown/TeX over PDF when no explicit language matches.
    for suffix in (".md", ".tex", ".pdf"):
        for path, found_suffix, _lang in candidates:
            if found_suffix == suffix:
                return path, suffix
    return None


def _statement_text(
    archive: SafeArchive, root: str, language: str, title: str
) -> tuple[StatementSections, str | None]:
    found = _find_statement_file(archive, root, language)
    if not found:
        return StatementSections("", "", "", ""), "没有可转换的题面（支持 .md / .tex；PDF-only 不支持）"
    path, suffix = found
    if suffix == ".pdf":
        return StatementSections("", "", "", ""), "PDF-only 题面不支持，请提供 .md 或 .tex"
    raw = archive.read_text(path, max_bytes=MAX_STATEMENT_BYTES)
    if suffix == ".md":
        markdown = raw
    else:
        markdown, extracted_title = latex_to_markdown(raw, default_title=title)
        if extracted_title and (not title or title == "未命名题目"):
            title = extracted_title
    return split_statement_sections(markdown, title=title), None


def _pairs_from_dir(archive: SafeArchive, directory: str) -> list[ParsedCase]:
    if not archive.is_dir(directory):
        return []
    cases: list[ParsedCase] = []
    inputs = sorted(
        path for path in archive.paths_under(directory)
        if path.lower().endswith(".in")
    )
    for input_path in inputs:
        output_path = input_path[:-3] + ".ans"
        if not archive.exists(output_path):
            raise PackageError(f"测试数据缺少对应 .ans: {input_path}")
        in_bytes = archive.read(input_path, max_bytes=MAX_CASE_BYTES)
        out_bytes = archive.read(output_path, max_bytes=MAX_CASE_BYTES)
        rel = input_path[len(directory):].lstrip("/")
        name = rel[:-3].replace("/", "_")[:64]
        cases.append(ParsedCase(name=name or "case", input=in_bytes, expected_output=out_bytes))
    return cases


def _submission_language(path: str) -> str:
    return _SUBMISSION_SUFFIXES.get(PurePosixPath(path).suffix.lower(), "")


def _first_submission(archive: SafeArchive, root: str) -> ParsedSolution | None:
    base = archive.join(root, "submissions/accepted") if root else "submissions/accepted"
    if not archive.is_dir(base):
        return None
    candidates: list[str] = []
    for path in archive.paths_under(base):
        language = _submission_language(path)
        if language:
            candidates.append(path)
    if not candidates:
        return None
    path = sorted(candidates)[0]
    try:
        code = archive.read(path, max_bytes=MAX_SOLUTION_BYTES).decode("utf-8", errors="replace")
    except PackageError:
        return None
    return ParsedSolution(language=_submission_language(path), code=code)


def _collect_assets(
    archive: SafeArchive, roots: list[str], texts: list[str]
) -> dict[str, bytes]:
    assets: dict[str, bytes] = {}
    for text in texts:
        for ref in collect_image_refs(text):
            if ref.lower().startswith(("http://", "https://", "data:", "//", "/api/")):
                continue
            if ref in assets:
                continue
            for root in roots:
                try:
                    path = archive.join(root, ref.split("#", 1)[0].split("?", 1)[0])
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
                break
    return assets


def parse_icpc(
    archive: SafeArchive, root: str = "", options: ParseOptions | None = None
) -> ParsedProblem:
    """Parse one Kattis / ICPC package rooted at `root`."""
    options = options or ParseOptions()
    manifest_path = archive.join(root, "problem.yaml") if root else "problem.yaml"
    if not archive.exists(manifest_path):
        manifest_path = archive.join(root, "problem.yml") if root else "problem.yml"
    raw_yaml = archive.read(manifest_path, max_bytes=MAX_MANIFEST_BYTES)
    if b"!!" in raw_yaml:
        raise PackageError("problem.yaml 不允许自定义标签")
    try:
        meta = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        raise PackageError(f"problem.yaml 解析失败: {exc}") from exc
    if not isinstance(meta, dict):
        raise PackageError("problem.yaml 必须是对象")

    title = _pick_language_name(meta.get("name"), options.language) or "未命名题目"
    limits = meta.get("limits") if isinstance(meta.get("limits"), dict) else {}
    time_value = limits.get("time_limit", limits.get("time"))
    try:
        time_limit_ms = int(round(float(time_value) * 1000)) if time_value is not None else 1000
    except (TypeError, ValueError):
        time_limit_ms = 1000
    try:
        memory_limit_mb = int(float(limits.get("memory", 256)))
    except (TypeError, ValueError):
        memory_limit_mb = 256
    warnings: list[str] = []
    if time_value is None:
        warnings.append("problem.yaml 未提供 time_limit，默认 1000ms（legacy Kattis 时间限制需目标系统配置）")
    if not limits.get("memory"):
        warnings.append("problem.yaml 未提供 memory，默认 256MB")

    # Unsupported problem types / validators.
    problem_type = meta.get("type", "pass-fail")
    type_text = " ".join(problem_type) if isinstance(problem_type, list) else _as_text(problem_type)
    unsupported: list[str] = []
    if any(word in type_text.lower() for word in ("scoring", "interactive", "multi-pass", "file-output", "submit-answer")):
        unsupported.append(f"Kattis problem type is not supported: {type_text}")
    validation = _as_text(meta.get("validation"), "default")
    if validation.lower().startswith("custom"):
        unsupported.append("Kattis custom output validators are not supported")
    output_validators = archive.join(root, "output_validators") if root else "output_validators"
    if archive.is_dir(output_validators) and archive.paths_under(output_validators):
        unsupported.append("Kattis output_validators are not supported")

    sections, statement_warning = _statement_text(archive, root, options.language, title)
    if statement_warning:
        unsupported.append(statement_warning)

    sample_dir = archive.join(root, "data/sample") if root else "data/sample"
    secret_dir = archive.join(root, "data/secret") if root else "data/secret"
    samples = _pairs_from_dir(archive, sample_dir)
    if len(samples) > 10:
        warnings.append("样例超过 10 组，仅导入前 10 组")
        samples = samples[:10]
    tests = _pairs_from_dir(archive, secret_dir)
    if options.include_samples_as_tests:
        sample_keys = {
            (sample.input.rstrip(), sample.expected_output.rstrip()) for sample in samples
        }
        tests = samples + [
            case for case in tests
            if (case.input.rstrip(), case.expected_output.rstrip()) not in sample_keys
        ]
    if not tests:
        warnings.append("没有 secret 测试数据，题目将以草稿导入")

    testdata_path = archive.join(root, "testdata.yaml") if root else "testdata.yaml"
    if archive.exists(testdata_path):
        warnings.append("testdata.yaml 的分组/评分规则未导入（PigeonOJ 不支持子任务计分）")
    attachments = archive.join(root, "attachments") if root else "attachments"
    if archive.is_dir(attachments) and archive.paths_under(attachments):
        warnings.append("attachments 未导入（平台暂无附件模型）")
    input_validators = archive.join(root, "input_validators") if root else "input_validators"
    if archive.is_dir(input_validators) and archive.paths_under(input_validators):
        warnings.append("input_validators 未执行（导入阶段不运行题目包代码）")

    solution = _first_submission(archive, root)
    solutions = [solution] if solution else []
    if not solutions:
        warnings.append("未找到 submissions/accepted 标程")

    texts = [
        sections.description, sections.input_description,
        sections.output_description, sections.note,
    ]
    roots_for_assets = [p for p in (
        archive.join(root, "statement") if root else "statement",
        archive.join(root, "problem_statement") if root else "problem_statement",
        root,
    ) if p]
    assets = _collect_assets(archive, roots_for_assets, texts)

    return ParsedProblem(
        title=title[:255],
        time_limit_ms=max(1, min(time_limit_ms, 3_600_000)),
        memory_limit_mb=max(1, min(memory_limit_mb, 4096)),
        description=sections.description or title,
        input_description=sections.input_description or "无",
        output_description=sections.output_description or "无",
        hint=sections.note or "",
        source=_source_text(meta.get("source")),
        has_spj=False,
        spj_code="",
        difficulty=None,
        samples=samples,
        tests=tests,
        solutions=solutions,
        tags=_keywords(meta.get("keywords")),
        assets=assets,
        warnings=warnings,
        unsupported_reasons=unsupported,
        source_format=PackageFormat.ICPC,
    )
