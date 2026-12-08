"""FPS（freeproblemset，HUSTOJ 题库交换格式）XML 题目导入本地数据库。

CLI 入口：解析 / 入库核心在 app/services/problem/importer.py（与
POST /admin/problems/import 管理端点共用，docs/contracts.md §7.8）。
本脚本补充 CLI 特有能力：URL（含 github blob 回退）/ 目录批量扫描 / dry-run。

状态语义（docs/contracts.md §7）：
- 有测试点且无 SPJ → published 直接可做；无测试点 → draft（待人工补点验题）
- 带 spj：默认跳过；--include-spj 时 checker 源码写暂存集并导入为草稿
  （验题通过后 apply 晋升，不再按标准比对导入）

用法（src/backend 目录，需本地 PG / MinIO 已启动、迁移已执行）：
  python -m scripts.import_fps_problems <fps.xml | fps.zip | URL> ...
  python -m scripts.import_fps_problems --dry-run <url>
  python -m scripts.import_fps_problems --include-spj --owner-email a@b.c <path>

- URL 支持 github.com blob 链接（raw 失败自动回退 api.github.com）
- --dry-run  只解析打印，不写库
- --limit N  可选：本次最多导入 N 题（默认不限，受包体积上限约束）
"""
from __future__ import annotations

import argparse
import asyncio
import re
import sys
import urllib.request
from pathlib import Path

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.user import Role, User, UserRole
from app.services.problem.formats.archive import SafeArchive, detect_format
from app.services.problem.formats.base import PackageError, PackageFormat, ParseOptions
from app.services.problem.formats.icpc import parse_icpc
from app.services.problem.formats.loj import is_loj_fps_xml, normalize_loj_items
from app.services.problem.formats.polygon import parse_polygon
from app.services.problem.importer import (
    FpsError,
    FpsItem,
    import_parsed_problems,
    parse_fps,
    read_archive,
)

USER_AGENT = "pigeonoj-fps-import/1.0"
HTTP_TIMEOUT = 120


# ---------- 数据获取（CLI 特有；API 端点为上传制无此层） ----------


def github_raw_fallbacks(url: str) -> list[str]:
    """github.com blob 链接 → raw 与 api.github.com 回退列表。"""
    m = re.match(r"^https?://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)$", url)
    if not m:
        return []
    owner, repo, ref, path = m.groups()
    from urllib.parse import quote
    return [
        f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{quote(path)}",
        f"https://api.github.com/repos/{owner}/{repo}/contents/{quote(path)}?ref={ref}",
    ]


def normalize_url(url: str) -> str:
    """URL 路径段 percent-encode（支持含中文的 github blob 链接）。"""
    from urllib.parse import quote, urlsplit, urlunsplit
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, quote(parts.path, safe="/%"),
                       parts.query, parts.fragment))


def http_get(url: str) -> bytes:
    last_err: Exception | None = None
    fallbacks = github_raw_fallbacks(url)
    # blob 页面本身是 HTML 无用，优先 raw / api 直链；非 github URL 原样请求
    candidates = fallbacks or [url]
    for candidate in candidates:
        try:
            headers = {"User-Agent": USER_AGENT}
            if "api.github.com" in candidate:
                headers["Accept"] = "application/vnd.github.raw"
            req = urllib.request.Request(normalize_url(candidate), headers=headers)
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                if resp.status != 200:
                    last_err = FpsError(f"HTTP {resp.status}: {candidate}")
                    continue
                data = resp.read()
            if data.lstrip()[:15].lower().startswith(b"<!doctype html") or \
                    data.lstrip()[:5].lower() == b"<html":
                last_err = FpsError(f"返回 HTML 而非题目数据: {candidate}")
                continue
            return data
        except OSError as exc:
            last_err = exc
    raise FpsError(f"下载失败 {url}: {last_err}")


def extract_if_zip(data: bytes, name: str) -> list[tuple[str, bytes]]:
    """Keep ZIP packages intact; plain XML/FPS files stay as-is."""
    return [(name, data)]


def load_source(src: str) -> list[tuple[str, bytes]]:
    """返回 [(名称, xml字节)]；本地文件/目录或 URL，自动识别 zip。

    目录：递归收集 *.xml / *.fps / *.zip（TK 题库批量下载后整目录导入）。
    """
    if re.match(r"^https?://", src):
        data = http_get(src)
        name = src.rsplit("/", 1)[-1].split("?")[0]
        return extract_if_zip(data, name)
    path = Path(src)
    if not path.exists():
        raise FpsError(f"路径不存在: {src}")
    if path.is_dir():
        out = []
        for f in sorted(path.rglob("*")):
            if f.is_file() and f.suffix.lower() in (".xml", ".fps", ".zip", ".kpp"):
                try:
                    out += extract_if_zip(f.read_bytes(), f.name)
                except FpsError as exc:
                    print(f"    ! 跳过 {f.name}: {exc}", file=sys.stderr)
        return out
    return extract_if_zip(path.read_bytes(), path.name)


async def resolve_owner(db, owner_email: str | None) -> User:
    if owner_email:
        user = (await db.execute(select(User).where(User.email == owner_email))).scalar_one_or_none()
        if user is None:
            raise FpsError(f"指定的 --owner-email 用户不存在: {owner_email}")
        return user
    admin = (
        await db.execute(
            select(User)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(Role.code == "admin", UserRole.scope == "global")
            .limit(1)
        )
    ).scalar_one_or_none()
    if admin is None:
        raise FpsError("库中没有全局 admin 用户（先跑 alembic upgrade head + bootstrap）")
    return admin


_STATUS_LABELS = {
    "published": "发布",
    "draft": "草稿（无测试点，待人工补点验题）",
    "draft_spj": "草稿（带特判程序，暂存待验题晋升）",
    "duplicate": "跳过-重复",
    "skipped_spj": "跳过-SPJ",
    "failed": "失败",
}


async def run(args: argparse.Namespace) -> int:
    xml_files: list[tuple[str, bytes]] = []
    for src in args.sources:
        try:
            xml_files += load_source(src)
        except FpsError as exc:
            print(f"[数据源失败] {src}: {exc}", file=sys.stderr)
    if not xml_files:
        print("没有可解析的数据源", file=sys.stderr)
        return 1

    parsed_all: list[FpsItem | object] = []
    for name, data in xml_files:
        try:
            fmt = PackageFormat(args.format) if args.format != "auto" else detect_format(data, name)
            if fmt == PackageFormat.LOJ:
                raw_items: list = []
                for _entry_name, xml in read_archive(data, name):
                    raw_items.extend(parse_fps(xml))
                parsed_all.extend(await asyncio.to_thread(normalize_loj_items, raw_items))
            elif fmt in (PackageFormat.POLYGON, PackageFormat.ICPC):
                archive = SafeArchive(data, name)
                manifest = "problem.xml" if fmt == PackageFormat.POLYGON else "problem.yaml"
                roots = archive.roots_for(manifest)
                if not roots and fmt == PackageFormat.ICPC:
                    roots = archive.roots_for("problem.yml")
                if not roots:
                    raise PackageError(f"题目包缺少 {manifest}")
                parser = parse_polygon if fmt == PackageFormat.POLYGON else parse_icpc
                options = ParseOptions(
                    language=args.language,
                    testset=args.testset,
                    include_samples_as_tests=args.include_samples,
                )
                parsed_all.extend(await asyncio.to_thread(
                    lambda: [parser(archive, root, options) for root in roots]
                ))
            else:
                xml_items: list = []
                raw_xmls = read_archive(data, name)
                for _entry_name, xml in raw_xmls:
                    xml_items.extend(parse_fps(xml))
                if args.format == "auto" and any(is_loj_fps_xml(xml) for _n, xml in raw_xmls):
                    parsed_all.extend(await asyncio.to_thread(normalize_loj_items, xml_items))
                else:
                    parsed_all.extend(xml_items)
        except (FpsError, PackageError) as exc:
            print(f"[解析失败] {name}: {exc}", file=sys.stderr)
    if not parsed_all:
        print("没有解析出任何题目", file=sys.stderr)
        return 1
    print(f"共解析出 {len(parsed_all)} 道题")

    for parsed in parsed_all:
        print(
            f"  {parsed.title[:40]} | 时限{parsed.time_limit_ms}ms "
            f"内存{parsed.memory_limit_mb}MB | 样例x{len(parsed.samples)} "
            f"测试点x{len(parsed.tests)} | spj={'Y' if parsed.has_spj else 'N'}"
            f" | 标程x{len(parsed.solutions)}"
        )
    if args.dry_run:
        return 0

    async with SessionLocal() as db:
        owner = await resolve_owner(db, args.owner_email)
        from app.repositories.problem import ProblemRepository
        signatures = await ProblemRepository(db).get_existing_title_signatures()
        outcomes, _truncated = await import_parsed_problems(
            db, owner, parsed_all,
            spj_mode="staged" if args.include_spj else "skip",
            limit=args.limit,
            known_signatures=signatures,
        )
    counts: dict[str, int] = {}
    for outcome in outcomes:
        counts[outcome.status] = counts.get(outcome.status, 0) + 1
        print(f"[{_STATUS_LABELS.get(outcome.status, outcome.status)}] {outcome.title}"
              + (f"：{outcome.message}" if outcome.message else ""))
    print("\n===== 汇总 =====")
    for status, label in _STATUS_LABELS.items():
        if counts.get(status):
            print(f"{label} {counts[status]}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("sources", nargs="+", help="fps .xml / .zip 本地路径或 URL（支持 github blob 链接）")
    ap.add_argument("--dry-run", action="store_true", help="只解析打印，不写库")
    ap.add_argument("--include-spj", action="store_true", help="导入带 spj 的题（checker 写暂存集并导入为草稿）")
    ap.add_argument("--owner-email", default=None, help="题目归属用户邮箱（缺省取首个全局 admin）")
    ap.add_argument("--limit", type=int, default=None, help="可选：本次最多导入 N 题（默认不限）")
    ap.add_argument("--format", choices=["auto", "fps", "loj", "polygon", "icpc"], default="auto",
                    help="题目包格式（fps=本 OJ 标准 FPS；loj=LibreOJ FPS；默认 auto 自动识别）")
    ap.add_argument("--language", default="en", help="题面语言（默认 en）")
    ap.add_argument("--testset", default=None, help="Polygon testset 名称（默认自动）")
    ap.add_argument("--include-samples", action="store_true",
                    help="把样例同时作为判题测试点导入")
    args = ap.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
