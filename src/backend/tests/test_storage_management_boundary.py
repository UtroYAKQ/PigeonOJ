"""Architecture guard: only admin resource management may remove stored objects."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest


@pytest.mark.no_db
def test_object_storage_physical_delete_has_one_application_entrypoint() -> None:
    backend = Path(__file__).resolve().parents[1]
    physical_delete_sites: list[str] = []
    conditional_delete_sites: list[str] = []
    retired_names = {"remove_blobs", "gc_blobs", "prune_test_cases", "storage_maintenance_loop", "schedule_object_cleanup"}
    for directory in (backend / "app", backend / "scripts"):
        for path in directory.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            relative = path.relative_to(backend).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute):
                    if node.attr in {"delete_object", "delete_objects"}:
                        physical_delete_sites.append(relative)
                    if node.attr == "delete_matching":
                        conditional_delete_sites.append(relative)
                    assert node.attr not in retired_names, f"Retired cleanup path: {relative}:{node.lineno}"
                elif isinstance(node, ast.Name):
                    assert node.id not in retired_names, f"Retired cleanup path: {relative}:{node.lineno}"
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    assert node.name not in retired_names, f"Retired cleanup path: {relative}:{node.lineno}"
    # The SDK adapter must have exactly one conditional physical delete and
    # the administrator's storage guard must be its only application caller.
    assert physical_delete_sites == ["app/core/storage.py"]
    assert conditional_delete_sites == ["app/services/storage_guard.py"]
