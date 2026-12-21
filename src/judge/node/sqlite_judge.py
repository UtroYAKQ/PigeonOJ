"""Trusted side of SQLite judging. No SQL interpreter or database handles here."""
from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from executor import ExecutionResult, PreparedSubmission, ResourceLimits

MAX_SNAPSHOT = 8 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
UNSUPPORTED = b"Unsupported SQLite schema"
CONFIG = b"Invalid SQLite test data or standard"
LIMIT = b"SQLite snapshot or output limit exceeded"


class SnapshotBudget:
    def __init__(self):
        self.remaining = MAX_TOTAL
        self.lock = threading.Lock()

    def reserve(self, size: int) -> bool:
        with self.lock:
            self.remaining -= size
            return self.remaining >= 0


@dataclass(frozen=True)
class SQLiteCase:
    standard_path: Path | None
    standard_sha256: bytes
    # Only verification jobs have an aggregate snapshot budget.
    reference: SnapshotBudget | None = None


def same_output(actual: bytes, expected: bytes) -> bool:
    return actual == expected


def schema_end(data: bytes) -> int:
    end = 8 + int.from_bytes(data[4:8])
    if not data.startswith(b"PSQ1") or not 10 <= end <= len(data) <= MAX_SNAPSHOT:
        raise ValueError("invalid snapshot")
    return end


def run_sqlite(submission: PreparedSubmission, stdin: bytes, expected: bytes | None,
               limits: ResourceLimits, stdin_path: Path | None, expected_path: Path | None,
               case: SQLiteCase | None) -> ExecutionResult:
    # Only Main.sql, the trusted entry point and the current .in are visible in the box.
    # Snapshot framing gets its own bounded allowance, separate from the query budget.
    output_limit = limits.output_limit_kb * 1024
    wire_limit = output_limit + MAX_SNAPSHOT + 5
    result = submission.worker.executor.run(
        [*submission.run_command, str(output_limit)], cwd=submission.workdir,
        stdin=stdin, stdin_path=stdin_path, output_limit=wire_limit,
        limits=replace(limits, output_limit_kb=(wire_limit + 1023) // 1024, process_limit=1),
    )

    def finish(status: str, message: bytes = b"", *, output=b"", standard=b""):
        return replace(result, status=status, stdout=output, stderr=message if case is None else b"",
                       message=message if case else b"", sqlite_standard=standard)

    ready = result.stderr.startswith(b"ready\n")
    error = result.stderr.removeprefix(b"ready\n")
    if result.status != "ok" or not ready:
        if error.startswith(b"unsupported\n"):
            return finish("system_error" if not ready or (case and case.reference) else "runtime_error", UNSUPPORTED)
        if not ready:
            return finish("system_error" if case else "runtime_error",
                          CONFIG if case else b"Initialization failed: " + error[:1000])
        if error == b"limit\n":
            return finish("output_limit_exceeded", LIMIT)
        return finish(result.status, b"SQLite execution failed" if case else error[:1000])

    try:
        wire = result.stdout
        end = 4 + int.from_bytes(wire[:4])
        data = wire[4:end]
        split = schema_end(data)
        marker, output = wire[end:end + 1], wire[end + 1:]
        if marker not in (b"0", b"1") or len(output) > output_limit:
            raise ValueError("invalid result")
        if case is None:
            try:
                output.decode("utf-8")
            except UnicodeDecodeError:
                return finish("runtime_error", b"SQLite output is not valid UTF-8 text")
            return finish("ok", output=output)
        if expected_path is not None:
            expected = expected_path.read_bytes()
        # Bind the private artifact to the exact input, .out presence/content.
        seed = hashlib.sha256(stdin_path.read_bytes() if stdin_path else stdin).digest()
        answer = hashlib.sha256(expected).digest() if expected is not None else bytes(32)
        header = b"PSDB2\0" + seed + answer
        if case.reference is None:
            if case.standard_path is None:
                raise ValueError("missing standard")
            artifact = case.standard_path.read_bytes()
            if hashlib.sha256(artifact).digest() != case.standard_sha256 or not artifact.startswith(header):
                raise ValueError("standard mismatch")
            standard = artifact[len(header):]
            if data[:split] != standard[:schema_end(standard)]:
                return finish("wrong_answer", b"SQLite schema mismatch")
            if data[split:] != standard[split:]:
                return finish("wrong_answer", b"SQLite data mismatch")
        if expected is not None:
            if marker != b"1":
                return finish("wrong_answer", b"SQLite query result missing")
            if not same_output(output, expected):
                return finish("wrong_answer", b"SQLite output mismatch")
        if case.reference is not None:
            if not case.reference.reserve(len(header) + len(data)):
                return finish("system_error", LIMIT)
            return finish("accepted", standard=header + data)
        return finish("accepted")
    except (OSError, ValueError):
        return finish("system_error", CONFIG)
