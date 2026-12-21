"""FPS（freeproblemset，HUSTOJ 题库交换格式）题库导入服务。

解析与入库核心，供两个入口共用（docs/contracts.md §7.8）：
- `POST /admin/problems/import`（管理端点，ZIP 上传一键导入，admin 权限）
- `scripts/import_fps_problems.py`（CLI，支持 URL / 目录 / dry-run）

入库语义：
- 解析 fps XML → 逐题建题（题面 / 样例 / 标程留档 → 测试点上传 MinIO → active_case_ids）
- 有测试点 → published（回填 verified_at，种子语义；同标题且同题面 sha256 才跳过）
- 无测试点 → draft
- `<spj>` 携带源码 → 随题写生效集（spj_oss_id），有测试点即 published，无需重新验题
- `<spj>` 仅有标记无源码 → 跳过（无法重建 checker，按标准比对会误判）
- `<difficulty>` 携带 CF 难度分 → 写入 problems.difficulty（NULL 或 >=0；导入/导出双向）
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import logging
import re
import uuid as uuid_mod
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import APIError, PARAM_FORMAT_INVALID, RESOURCE_NOT_FOUND
from app.core.storage import S3Error, get_storage
from app.enums import CaseStatus, ImportStatus, ProblemStatus, ProblemVisibility, TagStatus
from app.models.problem import Problem, ProblemCounter, ProblemTag, TestCase
from app.repositories.problem import ProblemRepository
from app.repositories.tag import TagRepository
from app.repositories.test_case import TestCaseRepository
from app.models.user import User
from app.services.problem.formats.archive import SafeArchive, detect_format
from app.services.problem.formats.base import (
    ExportItem,
    PackageError,
    PackageFormat,
    ParseOptions,
    ParsedProblem,
)
from app.services.problem.formats.exporters import build_batch_package, build_icpc_package, build_polygon_package
from app.services.problem.formats.icpc import parse_icpc
from app.services.problem.formats.loj import is_loj_fps_xml, normalize_loj_items
from app.services.problem.formats.polygon import parse_polygon
from app.services.problem.formats.statement import replace_image_refs
from app.utils.datetime import utcnow

logger = logging.getLogger(__name__)

MAX_CASE_BYTES = 8 * 1024 * 1024
MAX_SAMPLE_BYTES = 64 * 1024
MAX_SOLUTION_BYTES = 256 * 1024
# 特判程序源码上限（与 PUT /problems/{id}/spj 契约一致，docs/contracts.md §7）
MAX_SPJ_BYTES = 256 * 1024

# 上传压缩包大小上限（需同步调整网关 client_max_body_size）
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
# ZIP 解压炸弹护栏：单 XML ≤256MB、累计解压 ≤256MB
MAX_XML_BYTES = 256 * 1024 * 1024
MAX_EXTRACTED_BYTES = 256 * 1024 * 1024
# 导出上限：单次最多 20 题；原始内容总量护栏（XML 内存构建）
MAX_EXPORT_PROBLEMS = 20
MAX_EXPORT_TOTAL_BYTES = 256 * 1024 * 1024

# 题面图片（docs/contracts.md §7.8）：
# 平台只认 Markdown 生态（Hydro 系 fps 导出同款）——图片是题面字段里的
# ![](data:image/...;base64,...)。HTML <img> 形态不识别（原样保留；前端
# markdown-it html:false 下本就不渲染）。
# 导入：解出 base64 → 落 MinIO 导入人 images 空间（files 公开读白名单内，
#       与手工插图同读链路 /api/v1/files/{key}）→ 题面替换为 ![](站内 URL)；
#       单张 >5MB / 非 JPG/PNG/WEBP/GIF / 解码失败 → 占位文本（不保留 base64 噪音）
# 导出：站内插图 URL → 拉回对象存储 → ![](data:image/...;base64,...)（自包含，
#       跨站可迁移）；对象缺失 / 非图片类型保留原样
MAX_INLINE_IMAGE_BYTES = 5 * 1024 * 1024
MAX_INLINE_IMAGES_TOTAL = 20 * 1024 * 1024
_INLINE_IMAGE_TYPES = {"jpeg", "jpg", "png", "gif", "webp"}
_DATA_IMAGE_MD_RE = re.compile(
    r"!\[[^\]]*\]\(\s*data:image/([a-zA-Z0-9.+-]+)(?:;[^;\s\"']*)*;base64,"
    r"([A-Za-z0-9+/=\s]+?)\s*\)"
)
_DATA_IMAGE_HTML_RE = re.compile(
    r"data:image/([a-zA-Z0-9.+-]+)(?:;[^;\s\"']*)*;base64,([A-Za-z0-9+/=\s]+)"
)
_SITE_IMAGE_MD_RE = re.compile(r"!\[([^\]]*)\]\(/api/v1/files/([^)\s\"']+)\)")
_SITE_IMAGE_ANY_RE = re.compile(r"/api/v1/files/([^)\s\"'<>]+)")
_IMAGE_PLACEHOLDER = "（图片无法迁移：仅支持 JPG / PNG / WEBP / GIF，单张 ≤5MB）"

# HUSTOJ 导出常见未声明 HTML 实体（DTD 之外），统一替换为字面字符
HTML_ENTITIES = {
    "nbsp": "\u00a0", "ldquo": "\u201c", "rdquo": "\u201d", "lsquo": "\u2018",
    "rsquo": "\u2019", "mdash": "\u2014", "ndash": "\u2013", "hellip": "\u2026",
    "copy": "\u00a9", "reg": "\u00ae", "trade": "\u2122", "times": "\u00d7",
    "divide": "\u00f7", "plusmn": "\u00b1", "deg": "\u00b0", "middot": "\u00b7",
    "laquo": "\u00ab", "raquo": "\u00bb",
}
ENTITY_RE = re.compile(r"&(" + "|".join(HTML_ENTITIES) + r");")


class FpsError(Exception):
    pass


class FpsCase(BaseModel):
    """FPS 样例 / 测试点配对结果（样例与测试点同构）。"""

    name: str = ""
    input: str
    expected_output: str


class FpsSolution(BaseModel):
    """FPS <solution> 标程。"""

    language: str = ""
    code: str


class FpsItem(BaseModel):
    """parse_item 的解析结果（显式契约替代裸 dict，跨函数取键有类型保障）。"""

    title: str
    time_limit_ms: int
    memory_limit_mb: int
    description: str
    input_description: str
    output_description: str
    hint: str
    source: str
    has_spj: bool
    spj_code: str
    difficulty: int | None
    samples: list[FpsCase]
    tests: list[FpsCase]
    solutions: list[FpsSolution]
    tags: list[str]


@dataclass
class ImportOutcome:
    """单题导入结果（API 响应与 CLI 汇总共用）。"""

    title: str
    status: ImportStatus
    problem_id: str | None = None
    message: str | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class ImportSummary:
    """一次导入的汇总（total_parsed 含解析失败文件占位项）。"""

    total_parsed: int
    results: list[ImportOutcome] = field(default_factory=list)
    truncated: bool = False
    format: str = "fps"

    @property
    def imported(self) -> int:
        return sum(1 for o in self.results if o.status in (ImportStatus.PUBLISHED, ImportStatus.DRAFT, ImportStatus.DRAFT_SPJ))


def normalize_entities(data: bytes) -> bytes:
    text = data.decode("utf-8", errors="strict").lstrip("\ufeff")
    return ENTITY_RE.sub(lambda m: HTML_ENTITIES[m.group(1)], text).encode("utf-8")


def text_of(node: ET.Element | None) -> str:
    return (node.text or "").strip() if node is not None else ""


def parse_tags(item: ET.Element) -> list[str]:
    """解析 item 下 <tag> 与 <tags><tag> 标签名：去空白、去重、单名 ≤64、最多 8 个。"""
    names: list[str] = []
    for node in item.findall("tag") + item.findall("tags/tag"):
        name = text_of(node)[:64]
        if name and name not in names:
            names.append(name)
    return names[:8]


def parse_limits(node: ET.Element | None, default_unit: str, to_ms: bool) -> int:
    if node is None:
        return 1000 if to_ms else 256
    unit = (node.get("unit") or default_unit).strip().lower()
    try:
        value = float(text_of(node) or "0")
    except ValueError:
        value = 0.0
    if to_ms:
        ms = value * 1000 if unit in ("s", "sec") else value
        return max(1, min(int(round(ms)), 3_600_000))
    mb = value / 1024 if unit in ("kb", "k") else value * 1024 if unit == "gb" else value
    return max(1, min(int(round(mb)), 4096))


def _parse_difficulty(node: ET.Element | None) -> int | None:
    """解析 <difficulty> 元素为非负整数（CF 难度分）；无效值 → None。"""
    if node is None:
        return None
    try:
        val = int(float(text_of(node) or "0"))
    except ValueError:
        return None
    return val if val >= 0 else None


def pair_nodes(inputs: list[ET.Element], outputs: list[ET.Element],
               read, label: str) -> list[FpsCase]:
    """按文档顺序左右配对；双方均带 name 且不一致时警告（仍按顺序配对）。"""
    if len(inputs) != len(outputs):
        logger.warning(
            "%s输入/输出数量不一致（%s vs %s），按较少一侧截断",
            label, len(inputs), len(outputs),
        )
    pairs = []
    for i, (tin, tout) in enumerate(zip(inputs, outputs)):
        in_val, out_val = read(tin)[0], read(tout)[0]
        if not in_val and not out_val:
            logger.warning("跳过第 %s 组%s：两侧均为空", i + 1, label)
            continue
        if len(in_val.encode("utf-8")) > MAX_CASE_BYTES or \
                len(out_val.encode("utf-8")) > MAX_CASE_BYTES:
            logger.warning("跳过第 %s 组%s：单侧超过 8MB 上限", i + 1, label)
            continue
        name = tin.get("name") or tout.get("name") or ""
        if tin.get("name") and tout.get("name") and tin.get("name") != tout.get("name"):
            logger.warning(
                "第 %s 组%s name 不一致（%s / %s）",
                i + 1, label, tin.get('name'), tout.get('name'),
            )
        pairs.append(FpsCase(name=name, input=in_val, expected_output=out_val))
    return pairs


def parse_item(item: ET.Element) -> FpsItem:
    title = text_of(item.find("title")) or "未命名题目"
    samples = pair_nodes(item.findall("sample_input"), item.findall("sample_output"),
                         lambda e: (text_of(e),), "样例")
    samples = [
        s for s in samples
        if len(s.input.encode("utf-8")) <= MAX_SAMPLE_BYTES
        and len(s.expected_output.encode("utf-8")) <= MAX_SAMPLE_BYTES
    ][:10]
    tests = pair_nodes(item.findall("test_input"), item.findall("test_output"),
                       lambda e: (text_of(e), e.get("name")), "测试点")
    solutions = [
        FpsSolution(language=s.get("language") or "", code=text_of(s))
        for s in item.findall("solution")
    ]
    return FpsItem(
        title=title[:255],
        time_limit_ms=parse_limits(item.find("time_limit"), "s", to_ms=True),
        memory_limit_mb=parse_limits(item.find("memory_limit"), "mb", to_ms=False),
        description=text_of(item.find("description")),
        input_description=text_of(item.find("input")),
        output_description=text_of(item.find("output")),
        hint=text_of(item.find("hint")),
        source=text_of(item.find("source")),
        has_spj=item.find("spj") is not None,
        # <spj> 元素文本 = 特判程序源码（部分导出器仅作标记，文本为空时无法重建 checker）
        spj_code=text_of(item.find("spj")),
        difficulty=_parse_difficulty(item.find("difficulty")),
        samples=samples,
        tests=tests,
        solutions=solutions,
        tags=parse_tags(item),
    )


def parse_fps(data: bytes) -> list[FpsItem]:
    """解析 fps XML → FpsItem 列表；GBK 等编码错报时回退重解码。"""
    try:
        raw = normalize_entities(data)
    except UnicodeDecodeError:
        raw = ENTITY_RE.sub(
            lambda m: HTML_ENTITIES[m.group(1)],
            data.decode("gbk", errors="replace").lstrip("\ufeff"),
        ).encode("utf-8")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise FpsError(f"XML 解析失败: {exc}") from exc
    if root.tag != "fps":
        raise FpsError("根元素不是 <fps>")
    return [parse_item(node) for node in root.findall("item")]


async def _ensure_storage_for(items: list[FpsItem | ParsedProblem]) -> None:
    """Fail fast with an actionable error when test data needs MinIO."""
    if not any(
        getattr(item, "tests", None)
        or getattr(item, "spj_code", "")
        or getattr(item, "assets", None)
        for item in items
    ):
        return
    storage = get_storage()
    probe = getattr(storage, "ensure_ready", None)
    if probe is None:
        return
    try:
        await probe()
    except OSError as exc:
        raise FpsError(str(exc)) from exc


def _case_bytes(value: str | bytes) -> bytes:
    return value.encode("utf-8") if isinstance(value, str) else bytes(value)


def _case_text(value: str | bytes) -> str:
    return value if isinstance(value, str) else value.decode("utf-8", errors="replace")


def build_solution(solutions: list[FpsSolution]) -> str | None:
    blocks = []
    for s in solutions:
        lang = s.language or "text"
        blocks.append(f"标程（{lang}）\n\n```{lang.lower()}\n{s.code}\n```")
    joined = "\n\n".join(blocks)
    if len(joined.encode("utf-8")) > MAX_SOLUTION_BYTES:
        return None
    return joined or None


# ---------- 题面图片双向转换（导入 base64 → 站内插图；导出站内插图 → base64） ----------


def _rebuild_by_spans(text: str, matches: list[re.Match[str]], replacements: list[str]) -> str:
    """按 match span 重建文本（re.sub 不支持异步替换函数）。"""
    parts: list[str] = []
    last = 0
    for match, replacement in zip(matches, replacements, strict=True):
        parts.append(text[last:match.start()])
        parts.append(replacement)
        last = match.end()
    parts.append(text[last:])
    return "".join(parts)


async def convert_import_images(
    storage, owner_id, texts: dict[str, str | None]
) -> tuple[dict[str, str | None], list[str]]:
    """Import-side image conversion.

    Converts both Markdown `![](data:image/...;base64,...)` and HTML
    `<img src="data:image/...;base64,...">` into site-hosted image URLs.
    Oversize / unsupported / corrupt images become a placeholder.
    """
    uploaded: list[str] = []
    budget = MAX_INLINE_IMAGES_TOTAL
    cache: dict[str, str] = {}

    async def _upload(subtype: str, payload: str) -> str | None:
        nonlocal budget
        subtype = subtype.lower()
        payload = re.sub(r"\s+", "", payload)
        cached = cache.get(payload)
        if cached:
            return cached
        if subtype not in _INLINE_IMAGE_TYPES:
            return None
        try:
            content = base64.b64decode(payload)
        except ValueError:
            return None
        if not content or len(content) > MAX_INLINE_IMAGE_BYTES or len(content) > budget:
            return None
        key = f"users/{owner_id}/images/{uuid_mod.uuid4().hex}"
        stored = await storage.put_bytes(key, content, f"image/{subtype}")
        uploaded.append(stored.object_key)
        budget -= len(content)
        url = f"/api/v1/files/{stored.object_key}"
        cache[payload] = url
        return url

    async def _handle_markdown(match: re.Match[str]) -> str:
        url = await _upload(match.group(1), match.group(2))
        return f"![]({url})" if url else _IMAGE_PLACEHOLDER

    async def _handle_html(match: re.Match[str]) -> str:
        url = await _upload(match.group(1), match.group(2))
        return url or _IMAGE_PLACEHOLDER

    converted: dict[str, str | None] = {}
    for name, text in texts.items():
        if text and "data:image" in text:
            matches = list(_DATA_IMAGE_MD_RE.finditer(text))
            if matches:
                replacements = [await _handle_markdown(match) for match in matches]
                text = _rebuild_by_spans(text, matches, replacements)
            matches = list(_DATA_IMAGE_HTML_RE.finditer(text))
            if matches:
                replacements = [await _handle_html(match) for match in matches]
                text = _rebuild_by_spans(text, matches, replacements)
        converted[name] = text
    return converted, uploaded


async def materialize_package_assets(
    storage, owner_id, parsed: ParsedProblem
) -> tuple[dict[str, str | None], list[str]]:
    """Upload relative statement images from a package and rewrite references."""
    mapping: dict[str, str] = {}
    uploaded: list[str] = []
    budget = MAX_INLINE_IMAGES_TOTAL
    suffix_types = {
        ".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg",
        ".gif": "gif", ".webp": "webp",
    }
    for ref, content in parsed.assets.items():
        subtype = suffix_types.get(Path(ref).suffix.lower())
        if subtype is None or not content or len(content) > MAX_INLINE_IMAGE_BYTES \
                or len(content) > budget:
            mapping[ref] = _IMAGE_PLACEHOLDER
            continue
        key = f"users/{owner_id}/images/{uuid_mod.uuid4().hex}"
        stored = await storage.put_bytes(key, content, f"image/{subtype}")
        uploaded.append(stored.object_key)
        budget -= len(content)
        mapping[ref] = f"/api/v1/files/{stored.object_key}"
    texts = {
        "description": parsed.description,
        "input_description": parsed.input_description,
        "output_description": parsed.output_description,
        "hint": parsed.hint,
        "source": parsed.source,
        "solution_text": parsed.solution_text,
    }
    converted = {name: replace_image_refs(value, mapping) for name, value in texts.items()}
    return converted, uploaded


async def embed_export_images(
    storage, texts: dict[str, str | None]
) -> tuple[dict[str, str | None], int]:
    """导出侧：站内插图 Markdown `![alt](/api/v1/files/key)` → `![alt](data:image/...;base64,...)`。

    仅转换对象存储中真实存在且为 image/* 的引用；缺失 / 非图片保留原样。
    返回 (转换后字段, 转换图片的原始字节数)。
    """

    async def _data_uri(key: str) -> str | None:
        try:
            content, content_type = await storage.get_bytes(key)
        except (OSError, S3Error):
            return None
        if not content or not (content_type or "").startswith("image/"):
            return None
        return f"data:{content_type};base64,{base64.b64encode(content).decode('ascii')}"

    consumed = 0
    converted: dict[str, str | None] = {}
    for name, text in texts.items():
        if text and "/api/v1/files/" in text:
            matches = list(_SITE_IMAGE_MD_RE.finditer(text))
            if matches:
                replacements: list[str] = []
                for match in matches:
                    alt, key = match.group(1), match.group(2)
                    data_uri = await _data_uri(key)
                    if data_uri is None:
                        replacements.append(match.group(0))
                        continue
                    consumed += (len(data_uri) * 3) // 4  # base64 还原原始大小（护栏口径）
                    replacements.append(f"![{alt}]({data_uri})")
                text = _rebuild_by_spans(text, matches, replacements)
        converted[name] = text
    return converted, consumed


def extract_zip_xmls(data: bytes, name: str) -> list[tuple[str, bytes]]:
    """ZIP → [(归档内路径, xml 字节)]；兼容 cp437 中文文件名，逐条解压防炸弹。"""
    out: list[tuple[str, bytes]] = []
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                try:
                    filename = info.filename.encode("cp437").decode("gbk")
                except (UnicodeDecodeError, UnicodeEncodeError):
                    filename = info.filename
                if Path(filename).suffix.lower() not in (".xml", ".fps"):
                    continue
                # 先按声明大小拦截，再按实际解压字节复核（逐条 read，不批量展开）
                if info.file_size > MAX_XML_BYTES:
                    raise FpsError(f"压缩包超过 {MAX_XML_BYTES // (1024 * 1024)}MB 上限")
                if total + info.file_size > MAX_EXTRACTED_BYTES:
                    raise FpsError(f"压缩包超过 {MAX_EXTRACTED_BYTES // (1024 * 1024)}MB 上限")
                content = zf.read(info)
                if len(content) > MAX_XML_BYTES:
                    raise FpsError(f"压缩包超过 {MAX_XML_BYTES // (1024 * 1024)}MB 上限")
                if total + len(content) > MAX_EXTRACTED_BYTES:
                    raise FpsError(f"压缩包超过 {MAX_EXTRACTED_BYTES // (1024 * 1024)}MB 上限")
                total += len(content)
                out.append((f"{name}/{filename}", content))
    except zipfile.BadZipFile as exc:
        raise FpsError("ZIP 文件解析失败") from exc
    if not out:
        raise FpsError(f"zip 内没有 .xml/.fps 文件: {name}")
    return out


def read_archive(data: bytes, name: str) -> list[tuple[str, bytes]]:
    """上传内容 → [(名称, xml 字节)]；ZIP（按文件名或 PK 魔数识别）或单个 XML。"""
    if MAX_ARCHIVE_BYTES and len(data) > MAX_ARCHIVE_BYTES:
        raise FpsError(f"压缩包超过 {MAX_ARCHIVE_BYTES // (1024 * 1024)}MB 上限")
    if name.lower().endswith(".zip") or data[:2] == b"PK":
        return extract_zip_xmls(data, name)
    if not data.lstrip():
        raise FpsError("上传内容为空")
    return [(name or "fps.xml", data)]


async def ensure_tags(db: AsyncSession, problem_id: uuid_mod.UUID, names: list[str]) -> None:
    """关联题目标签：不存在按名新建、已归档恢复启用（导入专用，不报 1001）。"""
    if not names:
        return
    repo = TagRepository(db)
    existing = {tag.name: tag for tag in await repo.list_by_names(names)}
    ordered: list[ProblemTag] = []
    changed = False
    for name in names:
        tag = existing.get(name)
        if tag is None:
            tag = ProblemTag(name=name, status=TagStatus.ACTIVE)
            db.add(tag)
            changed = True
        elif tag.status != TagStatus.ACTIVE:
            tag.status = TagStatus.ACTIVE
            tag.updated_at = utcnow()
            changed = True
        ordered.append(tag)
    if changed:
        await db.flush()
    await repo.add_relations(problem_id, [tag.id for tag in ordered])


async def import_one(
    db: AsyncSession,
    storage,
    owner_id,
    parsed: FpsItem | ParsedProblem,
    *,
    visibility: ProblemVisibility = ProblemVisibility.PUBLIC,
) -> tuple[ImportStatus, uuid_mod.UUID]:
    """单题入库；返回 (结果状态, 题目 id)。失败时回滚并清理已上传对象。"""
    tests = parsed.tests
    has_checker = bool(parsed.spj_code.strip())
    # 有测试点 → published（种子语义，含带 SPJ 的题）；无测试点 → draft
    status = ProblemStatus.PUBLISHED if tests else ProblemStatus.DRAFT

    solution_text = build_solution(parsed.solutions) or getattr(parsed, "solution_text", "") or None
    problem = Problem(
        title=parsed.title,
        background=parsed.source or "无",
        description=parsed.description or parsed.title,
        input_description=parsed.input_description or "无",
        output_description=parsed.output_description or "无",
        note=parsed.hint or None,
        solution=solution_text,
        # FPS 的 sample_input/sample_output 是「展示样例」，落库必须用 SampleItem 契约
        # （input/output）；直接 model_dump 测试点结构会写成 expected_output，前端读不到 output
        samples=[
            {
                "input": _case_text(s.input),
                "output": _case_text(s.expected_output),
                **({"explanation": s.explanation} if getattr(s, "explanation", "") else {}),
            }
            for s in parsed.samples
        ],
        active_case_ids=[],
        pending_case_ids=None,
        case_status=CaseStatus.OK if tests else CaseStatus.EMPTY,
        time_limit_ms=parsed.time_limit_ms,
        memory_limit_mb=parsed.memory_limit_mb,
        owner_id=owner_id,
        visibility=visibility,
        status=status,
        difficulty=parsed.difficulty,
    )
    if status == ProblemStatus.PUBLISHED:
        now = datetime.now(timezone.utc)
        problem.verified_at = now
        problem.verified_by = owner_id
        problem.published_at = now
        # samples_updated_at 默认随 INSERT 走 DB now()（晚于上面的 app now），
        # 会触发 needs_reverification 的 samples_updated_at > verified_at 误判；
        # 统一钉到同一时刻，保证导入题「已验题」事实成立
        problem.samples_updated_at = now
    db.add(problem)
    await db.flush()
    db.add(ProblemCounter(problem_id=problem.id))
    await ensure_tags(db, problem.id, parsed.tags)

    uploaded: list[str] = []
    fields: dict[str, str | None] = {
        "description": parsed.description,
        "input_description": parsed.input_description,
        "output_description": parsed.output_description,
        "hint": parsed.hint,
        "source": parsed.source,
        "solution_text": getattr(parsed, "solution_text", ""),
    }
    # Package adapters carry relative image files; upload them first and rewrite
    # references before the generic base64/data-URI conversion below.
    if isinstance(parsed, ParsedProblem) and parsed.assets:
        package_fields, asset_keys = await materialize_package_assets(storage, owner_id, parsed)
        fields.update(package_fields)
        uploaded.extend(asset_keys)
    converted_fields, image_keys = await convert_import_images(storage, owner_id, fields)
    uploaded.extend(image_keys)
    problem.description = converted_fields["description"] or parsed.title
    problem.input_description = converted_fields["input_description"] or "无"
    problem.output_description = converted_fields["output_description"] or "无"
    problem.note = converted_fields["hint"] or None
    problem.background = converted_fields["source"] or "无"
    if getattr(parsed, "solution_text", ""):
        problem.solution = converted_fields.get("solution_text") or None
    # Polygon HTML fields are sanitized by the parser. Markdown statements keep
    # code blocks intact and are sanitized again by the frontend renderer.

    case_ids: list[str] = []
    try:
        if has_checker:
            spj_key = f"problems/{problem.id}/spj/{uuid_mod.uuid4()}/code"
            stored = await storage.put_bytes(spj_key, parsed.spj_code.encode("utf-8"),
                                            "text/x-c++src; charset=utf-8")
            spj_key = stored.object_key
            uploaded.append(spj_key)
            # 导入即可信：checker 直接写生效集（不再走暂存 → 验题 apply）
            problem.spj_oss_id = spj_key
        for idx, case in enumerate(tests):
            name = (case.name or "").strip()
            for suffix in (".in", ".out", ".txt"):
                if name.lower().endswith(suffix):
                    name = name[: -len(suffix)]
            name = (name or f"case{idx + 1:02d}")[:64]
            input_key = f"problems/{problem.id}/cases/{uuid_mod.uuid4()}/input"
            output_key = f"problems/{problem.id}/cases/{uuid_mod.uuid4()}/output"
            stored_input = await storage.put_bytes(input_key, _case_bytes(case.input),
                                                   "text/plain; charset=utf-8")
            input_key = stored_input.object_key
            stored_output = await storage.put_bytes(output_key, _case_bytes(case.expected_output),
                                                    "text/plain; charset=utf-8")
            output_key = stored_output.object_key
            uploaded += [input_key, output_key]
            row = TestCase(
                problem_id=problem.id,
                name=name,
                input_oss_id=input_key,
                expected_output_oss_id=output_key,
                sort_order=idx,
            )
            db.add(row)
            await db.flush()
            case_ids.append(str(row.id))
        problem.active_case_ids = case_ids
        await db.commit()
    except Exception:
        await db.rollback()
        for key in uploaded:
            try:
                await storage.delete(key)
            except Exception:  # noqa: S110 —— 清理尽力而为
                pass
        raise
    return ImportStatus.PUBLISHED if tests else ImportStatus.DRAFT, problem.id


async def import_parsed_problems(
    db: AsyncSession,
    owner: User,
    items: list[FpsItem | ParsedProblem],
    *,
    spj_mode: str = "skip",
    visibility: ProblemVisibility = ProblemVisibility.PUBLIC,
    limit: int | None = None,
    known_titles: set[str] | None = None,
    known_signatures: dict[str, set[str]] | None = None,
) -> tuple[list[ImportOutcome], bool]:
    """逐题导入（单题失败不阻断）；返回 (结果列表, 是否截断)。

    同名题不再无条件跳过：仅当标题相同且题面 sha256 也相同时判定 duplicate。
    known_titles 仅为旧调用方兼容保留；新调用方应传 known_signatures。
    不设题目数上限：压缩包内题目全部处理；limit 仅供调用方显式限制（CLI --limit）。
    """
    storage = get_storage()
    signatures = {key: set(value) for key, value in (known_signatures or {}).items()}
    outcomes: list[ImportOutcome] = []
    truncated = False
    for idx, parsed in enumerate(items):
        if limit is not None and idx >= limit:
            truncated = True
            break
        title = parsed.title
        signature = hashlib.sha256((parsed.description or "").encode("utf-8")).hexdigest()
        warnings = list(getattr(parsed, "warnings", []))
        unsupported = list(getattr(parsed, "unsupported_reasons", []))
        if unsupported:
            outcomes.append(ImportOutcome(
                title=title,
                status=ImportStatus.UNSUPPORTED,
                message="; ".join(unsupported)[:200],
                warnings=warnings,
            ))
            continue
        if known_signatures is not None and signature in signatures.get(title, set()):
            outcomes.append(ImportOutcome(title=title, status=ImportStatus.DUPLICATE, warnings=warnings))
            continue
        if parsed.has_spj:
            if spj_mode == "skip":
                outcomes.append(ImportOutcome(
                    title=title, status=ImportStatus.SKIPPED_SPJ, warnings=warnings,
                ))
                continue
            if not parsed.spj_code.strip():
                outcomes.append(ImportOutcome(
                    title=title, status=ImportStatus.SKIPPED_SPJ,
                    message="spj 标记无 checker 源码，无法重建特判程序",
                    warnings=warnings,
                ))
                continue
            if len(parsed.spj_code.encode("utf-8")) > MAX_SPJ_BYTES:
                outcomes.append(ImportOutcome(
                    title=title, status=ImportStatus.SKIPPED_SPJ,
                    message="checker 源码超过 256KB 上限", warnings=warnings,
                ))
                continue
        try:
            status, pid = await import_one(db, storage, owner.id, parsed, visibility=visibility)
            signatures.setdefault(title, set()).add(signature)
            outcomes.append(ImportOutcome(
                title=title, status=status, problem_id=str(pid), warnings=warnings,
            ))
        except Exception as exc:  # noqa: BLE001 —— 单题失败不阻断
            outcomes.append(ImportOutcome(
                title=title, status=ImportStatus.FAILED, message=str(exc)[:200], warnings=warnings,
            ))
    return outcomes, truncated


class ProblemImportService:
    """Problem package import service (POST /admin/problems/import).

    FpsError / PackageError are translated to API error 1001 at this boundary
    so routes stay unaware of service exception types.
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.problem_repo = ProblemRepository(db)

    @property
    def max_archive_bytes(self) -> int:
        """供 HTTP 入口按同一限额预读，避免路由层直连 services 模块。"""
        return MAX_ARCHIVE_BYTES

    async def import_archive(
        self,
        data: bytes,
        filename: str,
        *,
        owner: User,
        package_format: str = "auto",
        visibility: ProblemVisibility = ProblemVisibility.PUBLIC,
    ) -> ImportSummary:
        """ZIP / XML upload -> parse -> import. Formats: auto/fps/loj/polygon/icpc."""
        try:
            return await self._import(data, filename, owner, package_format, visibility)
        except (FpsError, PackageError) as exc:
            raise APIError(PARAM_FORMAT_INVALID, str(exc), 400) from exc

    def _resolve_format(self, data: bytes, filename: str, package_format: str) -> PackageFormat:
        if package_format != "auto":
            try:
                return PackageFormat(package_format.lower())
            except ValueError as exc:
                raise FpsError("format 仅支持 auto / fps / loj / polygon / icpc") from exc
        detected = detect_format(data, filename)
        return detected or PackageFormat.FPS

    async def _import(
        self, data: bytes, filename: str, owner: User, package_format: str, visibility: ProblemVisibility
    ) -> ImportSummary:
        fmt = self._resolve_format(data, filename, package_format)
        if fmt == PackageFormat.FPS:
            return await self._import_fps(
                data, filename, owner, visibility=visibility, auto_loj=(package_format == "auto"),
            )
        if fmt == PackageFormat.LOJ:
            return await self._import_fps(data, filename, owner, visibility=visibility, force_loj=True)
        return await self._import_package(data, filename, owner, fmt, visibility)

    async def _import_fps(
        self,
        data: bytes,
        filename: str,
        owner: User,
        *,
        visibility: ProblemVisibility,
        force_loj: bool = False,
        auto_loj: bool = False,
    ) -> ImportSummary:
        # ZIP 解压与 XML 解析是同步 CPU/IO：移出事件循环，避免大包阻塞全进程
        xml_files = await asyncio.to_thread(read_archive, data, filename)
        use_loj = force_loj or (
            auto_loj and any(is_loj_fps_xml(xml) for _name, xml in xml_files)
        )
        results: list[ImportOutcome] = []
        parsed: list[FpsItem] = []
        for name, xml in xml_files:
            try:
                parsed.extend(await asyncio.to_thread(parse_fps, xml))
            except FpsError as exc:
                results.append(ImportOutcome(
                    title=Path(name).name, status=ImportStatus.FAILED, message=str(exc),
                ))
        if not parsed:
            # 全部解析失败（如上传的单个 XML 非 fps 格式）→ 1001，不返回空成功结果
            if results:
                raise FpsError(results[0].message or "XML 解析失败")
            raise FpsError("没有解析出任何题目")
        imported: list[FpsItem | ParsedProblem] = (
            await asyncio.to_thread(normalize_loj_items, parsed) if use_loj else parsed
        )
        await _ensure_storage_for(imported)
        signatures = await self.problem_repo.get_existing_title_signatures()
        outcomes, truncated = await import_parsed_problems(
            self.db, owner, imported, spj_mode="import", visibility=visibility,
            known_signatures=signatures,
        )
        return ImportSummary(
            total_parsed=len(imported), results=results + outcomes,
            truncated=truncated,
            format=(PackageFormat.LOJ if use_loj else PackageFormat.FPS).value,
        )

    async def _import_package(
        self, data: bytes, filename: str, owner: User, fmt: PackageFormat, visibility: ProblemVisibility
    ) -> ImportSummary:
        archive = await asyncio.to_thread(SafeArchive, data, filename)
        if fmt == PackageFormat.POLYGON:
            manifest_names = ("problem.xml",)
            parser = parse_polygon
        else:
            manifest_names = ("problem.yaml", "problem.yml")
            parser = parse_icpc
        roots: list[str] = []
        for manifest in manifest_names:
            for root in archive.roots_for(manifest):
                if root not in roots:
                    roots.append(root)
        if not roots:
            raise FpsError("压缩包内没有题目清单文件")
        results: list[ImportOutcome] = []
        parsed: list[ParsedProblem] = []
        for root in roots:
            try:
                parsed.append(await asyncio.to_thread(parser, archive, root, ParseOptions()))
            except PackageError as exc:
                results.append(ImportOutcome(
                    title=root or Path(filename).name,
                    status=ImportStatus.FAILED,
                    message=str(exc)[:200],
                ))
        if not parsed:
            if results:
                raise FpsError(results[0].message or "题目包解析失败")
            raise FpsError("没有解析出任何题目")
        await _ensure_storage_for(parsed)
        signatures = await self.problem_repo.get_existing_title_signatures()
        outcomes, truncated = await import_parsed_problems(
            self.db, owner, parsed, spj_mode="import", visibility=visibility,
            known_signatures=signatures,
        )
        return ImportSummary(
            total_parsed=len(parsed), results=results + outcomes,
            truncated=truncated, format=fmt.value,
        )

    async def export_single(
        self,
        problem_id: uuid_mod.UUID,
        package_format: str = "fps",
        version: str = "2025-09",
    ) -> tuple[bytes, str, str]:
        """单题导出 → (内容, 文件名, media_type)；题目不存在 → 3001。"""
        try:
            fmt = PackageFormat(package_format)
        except ValueError as exc:
            raise APIError(PARAM_FORMAT_INVALID, "format 仅支持 fps / polygon / icpc", 400) from exc
        if fmt == PackageFormat.LOJ:
            raise APIError(PARAM_FORMAT_INVALID, "LOJ FPS 仅用于导入，不支持导出", 400)
        if fmt == PackageFormat.FPS:
            items, missing = await load_export_items(self.db, [problem_id])
            if missing:
                raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
            xml = await asyncio.to_thread(build_fps_xml, items)
            return xml, f"fps-{str(problem_id)[:8]}.xml", "application/xml"
        items, missing = await load_export_items(self.db, [problem_id], embed_images=False)
        if missing:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        try:
            if fmt == PackageFormat.POLYGON:
                payload = await asyncio.to_thread(build_polygon_package, items[0])
                filename = f"polygon-{str(problem_id)[:8]}.zip"
            else:
                payload = await asyncio.to_thread(build_icpc_package, items[0], version)
                filename = f"icpc-{str(problem_id)[:8]}.zip"
        except PackageError as exc:
            raise APIError(PARAM_FORMAT_INVALID, str(exc), 400) from exc
        return payload, filename, "application/zip"

    async def export_batch(
        self,
        problem_ids: list[uuid_mod.UUID],
        package_format: str = "fps",
        version: str = "2025-09",
    ) -> tuple[bytes, str, int]:
        """批量导出 → (zip 字节, 附件文件名, 题数)。"""
        if len(problem_ids) > MAX_EXPORT_PROBLEMS:
            raise APIError(
                PARAM_FORMAT_INVALID, f"单次最多导出 {MAX_EXPORT_PROBLEMS} 题，请分批导出", 400
            )
        try:
            fmt = PackageFormat(package_format)
        except ValueError as exc:
            raise APIError(PARAM_FORMAT_INVALID, "format 仅支持 fps / polygon / icpc", 400) from exc
        if fmt == PackageFormat.LOJ:
            raise APIError(PARAM_FORMAT_INVALID, "LOJ FPS 仅用于导入，不支持导出", 400)
        if fmt == PackageFormat.FPS:
            items, _missing = await load_export_items(self.db, problem_ids)
            if not items:
                raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
            xml = await asyncio.to_thread(build_fps_xml, items)

            def _zip_payload() -> bytes:
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                    zf.writestr("fps.xml", xml)
                return buf.getvalue()

            payload = await asyncio.to_thread(_zip_payload)
            date = datetime.now(timezone.utc).strftime("%Y%m%d")
            return payload, f"fps-export-{date}.zip", len(items)
        items, _missing = await load_export_items(self.db, problem_ids, embed_images=False)
        if not items:
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        try:
            payload = await asyncio.to_thread(build_batch_package, items, fmt.value, version)
        except PackageError as exc:
            raise APIError(PARAM_FORMAT_INVALID, str(exc), 400) from exc
        date = datetime.now(timezone.utc).strftime("%Y%m%d")
        return payload, f"{fmt.value}-export-{date}.zip", len(items)


# ---------- 导出（FPS XML 构建，与导入共用格式语义） ----------


async def load_export_items(
    db: AsyncSession, problem_ids: list[uuid_mod.UUID], *, embed_images: bool = True
) -> tuple[list[ExportItem], list[uuid_mod.UUID]]:
    """读取题目与**生效集**数据 → ExportItem 列表；返回 (可导出项, 未找到的 id)。

    只导出生效内容（active_case_ids / spj_oss_id / samples），暂存未晋升改动不导出。
    embed_images=True 时把站内插图转成 base64（FPS 自包含 XML）；
    False 时保留站内 URL，并返回原始图片字节供 Polygon/ICPC 包写入附件。
    """
    storage = get_storage()
    items: list[ExportItem] = []
    missing: list[uuid_mod.UUID] = []
    total_bytes = 0
    # 去重并一次批量取题目与测试点（避免逐题 N+1）
    unique_ids: list[uuid_mod.UUID] = []
    for pid in problem_ids:
        if pid not in unique_ids:
            unique_ids.append(pid)
    problems = {p.id: p for p in await ProblemRepository(db).get_by_ids(unique_ids)}
    tag_rows = await TagRepository(db).tags_for_problems(list(problems))
    case_rows: dict[uuid_mod.UUID, dict[uuid_mod.UUID, TestCase]] = {}
    for row in await TestCaseRepository(db).list_by_problem_ids(list(problems)):
        case_rows.setdefault(row.problem_id, {})[row.id] = row
    # 对象存储并发拉取上限（与提交详情输出拉取同量级：压平延迟、避免瞬时打满 MinIO）
    semaphore = asyncio.Semaphore(8)

    async def _fetch(oss_id: str) -> bytes:
        async with semaphore:
            raw, _ = await storage.get_bytes(oss_id)
            return raw

    async def _fetch_pair(input_id: str, expected_id: str) -> tuple[bytes, bytes]:
        async with semaphore:
            input_bytes, _ = await storage.get_bytes(input_id)
            expected_bytes, _ = await storage.get_bytes(expected_id)
            return input_bytes, expected_bytes

    for pid in unique_ids:
        problem = problems.get(pid)
        if problem is None:
            missing.append(pid)
            continue
        if problem.sqlite_standards is not None:
            raise APIError(PARAM_FORMAT_INVALID, "SQLite 题暂不支持题目包导出", 400)
        rows = case_rows.get(pid, {})
        # 生效测试点先解析（跳过非法 id / 缺失行），再并发拉取输入与期望输出
        fetch_rows: list[TestCase] = []
        for raw_id in problem.active_case_ids or []:
            try:
                row = rows.get(uuid_mod.UUID(str(raw_id)))
            except ValueError:
                continue
            if row is not None:
                fetch_rows.append(row)
        fetched: list[tuple[bytes, bytes]] = list(await asyncio.gather(*(
            _fetch_pair(row.input_oss_id, row.expected_output_oss_id) for row in fetch_rows
        )))
        tests: list[dict] = []
        for idx, (input_bytes, expected_bytes) in enumerate(fetched):
            total_bytes += len(input_bytes) + len(expected_bytes)
            tests.append({
                "name": (fetch_rows[idx].name or f"case{idx + 1:02d}")[:64],
                "input": input_bytes,
                "expected_output": expected_bytes,
            })
        spj_code = None
        if problem.spj_oss_id:
            raw = await _fetch(problem.spj_oss_id)
            spj_code = raw.decode("utf-8", errors="replace")
            total_bytes += len(raw)
        fields = {
            "description": problem.description,
            "input_description": problem.input_description,
            "output_description": problem.output_description,
            "note": problem.note,
            "background": problem.background,
        }
        images: dict[str, tuple[bytes, str]] = {}
        if embed_images:
            # 站内插图 → base64 data URI（自包含 XML，跨站可迁移）；字节数计入总量护栏
            converted_fields, image_bytes = await embed_export_images(storage, fields)
            total_bytes += image_bytes
        else:
            converted_fields = fields
            for value in fields.values():
                for match in _SITE_IMAGE_ANY_RE.finditer(value or ""):
                    key = match.group(1)
                    url = f"/api/v1/files/{key}"
                    if url in images:
                        continue
                    try:
                        content, content_type = await storage.get_bytes(key)
                    except (OSError, S3Error):
                        continue
                    if content and (content_type or "").startswith("image/"):
                        images[url] = (content, content_type)
                        total_bytes += len(content)
        if total_bytes > MAX_EXPORT_TOTAL_BYTES:
            raise FpsError("导出内容超过 256MB 上限，请分批导出")
        items.append(ExportItem(
            problem_id=problem.id,
            title=problem.title,
            time_limit_ms=problem.time_limit_ms,
            memory_limit_mb=problem.memory_limit_mb,
            description=converted_fields["description"],
            input_description=converted_fields["input_description"],
            output_description=converted_fields["output_description"],
            note=converted_fields["note"],
            background=converted_fields["background"],
            solution=problem.solution,
            samples=[
                {
                    "input": s.get("input") or "",
                    "output": s.get("output") or "",
                    **({"explanation": s.get("explanation")} if s.get("explanation") else {}),
                }
                for s in (problem.samples or [])
                if isinstance(s, dict)
            ],
            tests=tests,
            spj_code=spj_code,
            difficulty=problem.difficulty,
            tags=[tag.name for tag in tag_rows.get(pid, [])],
            images=images,
        ))
    return items, missing


def build_fps_xml(items: list[ExportItem]) -> bytes:
    """ExportItem 列表 → fps XML 字节（ElementTree 构建，字段自动转义）。

    字段映射与导入反向一致：time_limit unit=ms（导入原样取 ms）、memory_limit unit=mb、
    note → hint、background → source、官方题解 → solution language=markdown、
    生效特判源码 → spj（导入侧直接写生效集）、difficulty → <difficulty>（CF 难度分）。
    """
    fps = ET.Element("fps")
    for it in items:
        item = ET.SubElement(fps, "item")
        ET.SubElement(item, "title").text = it.title
        ET.SubElement(item, "time_limit", {"unit": "ms"}).text = str(it.time_limit_ms)
        ET.SubElement(item, "memory_limit", {"unit": "mb"}).text = str(it.memory_limit_mb)
        ET.SubElement(item, "description").text = it.description
        if it.input_description:
            ET.SubElement(item, "input").text = it.input_description
        if it.output_description:
            ET.SubElement(item, "output").text = it.output_description
        if it.note:
            ET.SubElement(item, "hint").text = it.note
        if it.background and it.background != "无":
            ET.SubElement(item, "source").text = it.background
        for sample in it.samples:
            ET.SubElement(item, "sample_input").text = sample["input"]
            ET.SubElement(item, "sample_output").text = sample["output"]
        for case in it.tests:
            ET.SubElement(item, "test_input", {"name": case["name"]}).text = (
                case["input"].decode("utf-8", errors="replace")
            )
            ET.SubElement(item, "test_output", {"name": case["name"]}).text = (
                case["expected_output"].decode("utf-8", errors="replace")
            )
        if it.solution:
            ET.SubElement(item, "solution", {"language": "markdown"}).text = it.solution
        if it.spj_code:
            ET.SubElement(item, "spj").text = it.spj_code
        if it.difficulty is not None:
            ET.SubElement(item, "difficulty").text = str(it.difficulty)
        for tag in it.tags:
            ET.SubElement(item, "tag").text = tag
    return ET.tostring(fps, encoding="utf-8", xml_declaration=True)
