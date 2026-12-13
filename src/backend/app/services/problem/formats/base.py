"""Shared model for problem package import/export adapters."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

# Keep these limits in sync with docs/contracts.md §7.8.
MAX_CASE_BYTES = 8 * 1024 * 1024
MAX_SAMPLE_BYTES = 64 * 1024
MAX_SOLUTION_BYTES = 256 * 1024
MAX_SPJ_BYTES = 256 * 1024
MAX_STATEMENT_BYTES = 5 * 1024 * 1024
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
MAX_INLINE_IMAGE_BYTES = 5 * 1024 * 1024
MAX_INLINE_IMAGES_TOTAL = 20 * 1024 * 1024
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
MAX_EXTRACTED_BYTES = 256 * 1024 * 1024
MAX_ENTRIES = 10_000


class PackageFormat(StrEnum):
    """Problem package formats accepted by the admin import/export endpoints."""

    FPS = "fps"
    LOJ = "loj"
    POLYGON = "polygon"
    ICPC = "icpc"


class PackageError(Exception):
    """Fatal package parse error (mapped to API error code 1001)."""


@dataclass
class ParsedCase:
    """One sample or test case. Inputs are bytes so binary data is not corrupted."""

    name: str = ""
    input: bytes = b""
    expected_output: bytes = b""
    explanation: str = ""


@dataclass
class ParsedSolution:
    """A solution source file from a package."""

    language: str = ""
    code: str = ""


@dataclass
class ParsedProblem:
    """Format-neutral problem payload consumed by importer.import_one.

    The field names intentionally mirror FpsItem so the persistence code can
    accept both old FPS results and new package adapters.
    """

    title: str
    time_limit_ms: int
    memory_limit_mb: int
    description: str
    input_description: str
    output_description: str
    hint: str = ""
    source: str = ""
    has_spj: bool = False
    spj_code: str = ""
    difficulty: int | None = None
    samples: list[ParsedCase] = field(default_factory=list)
    tests: list[ParsedCase] = field(default_factory=list)
    solutions: list[ParsedSolution] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    # Extra formats can carry an editorial as Markdown (not code).
    solution_text: str = ""
    # Relative statement assets -> bytes. The importer uploads and rewrites refs.
    assets: dict[str, bytes] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    unsupported_reasons: list[str] = field(default_factory=list)
    source_format: PackageFormat = PackageFormat.FPS


@dataclass
class ParseOptions:
    """Parser options shared by Polygon / ICPC adapters."""

    language: str = "en"
    # Polygon testset name; None means auto-detect (prefer "tests").
    testset: str | None = None
    # Import sample cases as active test cases too. Package semantics treat
    # samples as judged data; PigeonOJ normally displays them separately.
    include_samples_as_tests: bool = True


@dataclass
class ExportItem:
    """One problem's effective-set payload used by all exporters."""

    problem_id: UUID
    title: str
    time_limit_ms: int
    memory_limit_mb: int
    description: str
    input_description: str | None
    output_description: str | None
    note: str | None
    background: str | None
    solution: str | None
    samples: list[dict]
    tests: list[dict]  # [{"name", "input"(bytes), "expected_output"(bytes)}]
    spj_code: str | None
    difficulty: int | None = None
    tags: list[str] = field(default_factory=list)
    # For non-FPS exports: site image URL -> (bytes, content_type)
    images: dict[str, tuple[bytes, str]] = field(default_factory=dict)
