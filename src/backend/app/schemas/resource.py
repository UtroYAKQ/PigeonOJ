"""Read-only admin object-storage inventory and preview contracts."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

ResourceKind = Literal["public", "private", "inbox", "thumbnail", "other"]
ResourceStatus = Literal["referenced", "unreferenced", "unknown"]


class ResourceItem(BaseModel):
    object_key: str
    kind: ResourceKind
    status: ResourceStatus
    size: int
    last_modified: datetime


class ResourceSnapshot(BaseModel):
    scanned_at: datetime
    scan_complete: bool
    items: list[ResourceItem]


class ResourceSummary(BaseModel):
    count: int
    bytes: int
    referenced_count: int
    unreferenced_count: int


class ResourcePage(BaseModel):
    scanned_at: datetime
    scan_complete: bool
    summary: ResourceSummary
    items: list[ResourceItem]
    total: int
    page: int
    page_size: int



class ResourcePreview(BaseModel):
    content: str | None
    truncated: bool = False
    problem_title: str | None = None
