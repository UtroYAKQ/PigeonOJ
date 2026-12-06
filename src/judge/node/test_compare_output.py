"""默认输出比较：忽略末尾空白与末尾空行，行内严格。"""
from __future__ import annotations

import tempfile
from pathlib import Path

from executor import _same_output, _same_output_file


def test_same_output_tolerates_trailing_blank_lines_and_spaces() -> None:
    assert _same_output(b"1\n", b"1")
    assert _same_output(b"1\n\n", b"1")
    assert _same_output(b"1\n  \n\t\n", b"1\n")
    assert not _same_output(b"1\n\n2\n", b"1\n2\n")
    assert not _same_output(b"1\n", b"2\n")


def test_same_output_file_tolerates_trailing_blank_lines_and_spaces(tmp_path: Path) -> None:
    expected = tmp_path / "1.out"
    expected.write_bytes(b"1\n2\n")
    assert _same_output_file(b"1\n2\n", expected)
    assert _same_output_file(b"1\n2", expected)
    assert _same_output_file(b"1  \n2\t\n", expected)
    assert _same_output_file(b"1\n2\n\n", expected)
    assert _same_output_file(b"1\n2\n \n\t\n", expected)
    assert not _same_output_file(b"1\n2\n3\n", expected)
    assert not _same_output_file(b"1\n3\n", expected)


def test_expected_trailing_blank_lines_do_not_penalize_fewer_actual() -> None:
    with tempfile.TemporaryDirectory() as directory:
        expected = Path(directory) / "1.out"
        expected.write_bytes(b"1\n2\n\n")
        assert _same_output_file(b"1\n2\n", expected)