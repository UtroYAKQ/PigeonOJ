"""Admin object-storage catalog and permission-checked preview contracts."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

ResourceKind = Literal["public", "private", "inbox", "thumbnail", "other"]
ResourceStatus = Literal["referenced", "unreferenced", "unknown"]


class ResourceReferenceSource(BaseModel):
    source_type: str
    count: int


class ResourceItem(BaseModel):
    object_key: str
    kind: ResourceKind
    status: ResourceStatus
    size: int | None
    last_modified: datetime | None
    reference_count: int
    reference_sources: list[ResourceReferenceSource]
    can_cleanup: bool
    cleanup_pending: bool
    can_retry_cleanup: bool


class ResourceSummary(BaseModel):
    count: int
    bytes: int
    referenced_count: int
    unreferenced_count: int


class ResourcePage(BaseModel):
    scanned_at: datetime | None
    scan_complete: bool
    references_complete: bool
    metadata_complete: bool
    summary: ResourceSummary
    items: list[ResourceItem]
    total: int
    page: int
    page_size: int



class ResourcePreview(BaseModel):
    content: str | None
    truncated: bool = False
    problem_title: str | None = None
