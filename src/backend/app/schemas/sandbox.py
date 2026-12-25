"""system_configs 中语言执行环境的强类型契约。"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter

LANGUAGE_CONFIG_CATEGORY = "sandbox"
LANGUAGE_CONFIG_KEY = "sandbox.languages"

Ratio = Annotated[float, Field(strict=True, gt=0, le=100, allow_inf_nan=False)]
# 旧列为 PostgreSQL INTEGER；保留 NULL 与 0 的既有含义，并拒绝非法负数。
Limit = Annotated[int, Field(strict=True, ge=0, le=2_147_483_647)]
LanguageName = Annotated[str, Field(strict=True, min_length=1, max_length=32)]


class LanguageConfig(BaseModel):
    """完整且不可变的语言执行配置快照；禁止缺字段、隐式类型转换或额外字段。"""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    created_at: AwareDatetime
    updated_at: AwareDatetime
    cpu_limit: Limit | None
    time_ratio: Ratio
    memory_ratio: Ratio
    memory_min_mb: Limit
    process_limit: Limit | None
    filesystem_readonly: Annotated[bool, Field(strict=True)]
    output_limit_kb: Limit | None
    disk_quota_mb: Limit | None
    cpu_cores: Limit | None
    network_enabled: Annotated[bool, Field(strict=True)]
    is_enabled: Annotated[bool, Field(strict=True)]


LANGUAGE_CONFIGS = TypeAdapter(dict[LanguageName, LanguageConfig])
