"""Safe ZIP access and package format detection."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import PurePosixPath

from app.services.problem.formats.base import (
    MAX_ARCHIVE_BYTES,
    MAX_ENTRIES,
    MAX_EXTRACTED_BYTES,
    MAX_MANIFEST_BYTES,
    PackageError,
    PackageFormat,
)

_DRIVE_RE = re.compile(r"^[A-Za-z]:")
_MANIFEST_NAMES = ("problem.xml", "problem.yaml", "problem.yml")


def _normalize_entry_name(name: str) -> str:
    """Normalize ZIP entry names and reject traversal / absolute paths."""
    if not name or "\x00" in name:
        raise PackageError("压缩包包含非法文件名")
    path = name.replace("\\", "/")
    if path.startswith("/") or _DRIVE_RE.match(path):
        raise PackageError(f"压缩包包含绝对路径: {name}")
    parts = [part for part in path.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise PackageError(f"压缩包包含路径穿越: {name}")
    if not parts:
        raise PackageError("压缩包包含空文件名")
    return "/".join(parts)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == 0o120000


class SafeArchive:
    """Read-only ZIP façade with path and zip-bomb guards.

    Entries are read lazily; `read()` enforces the per-file and cumulative
    uncompressed limits. Parsers should only access paths through this class.
    """

    def __init__(self, data: bytes, filename: str = "") -> None:
        if len(data) > MAX_ARCHIVE_BYTES:
            raise PackageError(f"压缩包超过 {MAX_ARCHIVE_BYTES // (1024 * 1024)}MB 上限")
        self.filename = filename
        try:
            self._zf = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile as exc:
            raise PackageError("ZIP 文件解析失败") from exc
        self._entries: dict[str, zipfile.ZipInfo] = {}
        self._read_total = 0
        for info in self._zf.infolist():
            if info.is_dir():
                continue
            if _is_symlink(info):
                raise PackageError(f"压缩包包含符号链接: {info.filename}")
            path = _normalize_entry_name(info.filename)
            if path in self._entries:
                raise PackageError(f"压缩包包含重复文件: {path}")
            self._entries[path] = info
        if len(self._entries) > MAX_ENTRIES:
            raise PackageError(f"压缩包文件数超过 {MAX_ENTRIES} 上限")

    @property
    def paths(self) -> list[str]:
        return sorted(self._entries)

    def exists(self, path: str) -> bool:
        try:
            return _normalize_entry_name(path) in self._entries
        except PackageError:
            return False

    def is_dir(self, path: str) -> bool:
        """Virtual directory check (ZIPs often omit explicit directory entries)."""
        try:
            prefix = _normalize_entry_name(path).rstrip("/") + "/"
        except PackageError:
            return False
        return any(entry.startswith(prefix) for entry in self._entries)

    def read(self, path: str, *, max_bytes: int = MAX_MANIFEST_BYTES) -> bytes:
        normalized = _normalize_entry_name(path)
        info = self._entries.get(normalized)
        if info is None:
            raise PackageError(f"压缩包缺少文件: {path}")
        if info.file_size > max_bytes:
            raise PackageError(f"文件超过大小上限: {path}")
        if self._read_total + info.file_size > MAX_EXTRACTED_BYTES:
            raise PackageError(
                f"压缩包超过 {MAX_EXTRACTED_BYTES // (1024 * 1024)}MB 解压上限"
            )
        try:
            content = self._zf.read(info)
        except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
            raise PackageError(f"文件解压失败: {path}") from exc
        if len(content) > max_bytes:
            raise PackageError(f"文件超过大小上限: {path}")
        if self._read_total + len(content) > MAX_EXTRACTED_BYTES:
            raise PackageError(
                f"压缩包超过 {MAX_EXTRACTED_BYTES // (1024 * 1024)}MB 解压上限"
            )
        self._read_total += len(content)
        return content

    def read_text(self, path: str, *, max_bytes: int = MAX_MANIFEST_BYTES) -> str:
        raw = self.read(path, max_bytes=max_bytes).lstrip(b"\xef\xbb\xbf")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            # Older Polygon/HUSTOJ packages occasionally use GBK.
            return raw.decode("gbk", errors="replace")

    def manifest_paths(self, names: tuple[str, ...] = _MANIFEST_NAMES) -> list[str]:
        names_set = set(names)
        return [path for path in self.paths if PurePosixPath(path).name in names_set]

    def roots_for(self, manifest_name: str) -> list[str]:
        """Return package roots (directory prefixes) containing a manifest."""
        roots: list[str] = []
        for path in self.paths:
            if PurePosixPath(path).name != manifest_name:
                continue
            root = path.rsplit("/", 1)[0] if "/" in path else ""
            if root not in roots:
                roots.append(root)
        return roots

    def join(self, root: str, relative: str) -> str:
        rel = relative.replace("\\", "/").lstrip("./")
        if rel.startswith("/"):
            rel = rel[1:]
        full = f"{root}/{rel}" if root else rel
        return _normalize_entry_name(full)

    def paths_under(self, root: str) -> list[str]:
        prefix = f"{root}/" if root else ""
        return [path for path in self.paths if path.startswith(prefix)]


def detect_format(data: bytes, filename: str = "") -> PackageFormat | None:
    """Detect a package format from the uploaded bytes.

    Returns None when the payload is neither a recognized package nor FPS;
    the caller then falls back to the existing FPS XML reader for its own
    detailed error messages.
    """
    is_zip = filename.lower().endswith((".zip", ".kpp")) or data[:2] == b"PK"
    if is_zip:
        try:
            archive = SafeArchive(data, filename)
        except PackageError:
            return None
        if archive.roots_for("problem.xml"):
            return PackageFormat.POLYGON
        if archive.roots_for("problem.yaml") or archive.roots_for("problem.yml"):
            return PackageFormat.ICPC
        return None
    stripped = data.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped.startswith(b"<") and b"<fps" in stripped[:512].lower():
        return PackageFormat.FPS
    return None
