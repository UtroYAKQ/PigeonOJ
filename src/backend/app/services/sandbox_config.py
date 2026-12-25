"""语言执行环境统一读取：KV 域快照 → 强类型语言设置。"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Any

from pydantic import ValidationError

from app.core.exceptions import APIError, PARAM_FORMAT_INVALID, SYSTEM_INTERNAL_ERROR
from app.schemas.sandbox import LANGUAGE_CONFIG_CATEGORY, LANGUAGE_CONFIG_KEY, LANGUAGE_CONFIGS, LanguageConfig
from app.services.system_config import ConfigService


def parse_language_configs(value: Any) -> dict[str, LanguageConfig]:
    """配置缺失/损坏不得隐式扩大判题限制；拒绝整份无效配置。"""
    try:
        return LANGUAGE_CONFIGS.validate_python(value)
    except ValidationError as exc:
        raise APIError(SYSTEM_INTERNAL_ERROR, "语言执行环境配置不合法", 500) from exc


@dataclass(frozen=True)
class SandboxSnapshot:
    """单次业务操作使用的语言环境及频控快照。"""

    languages: dict[str, LanguageConfig]
    cooldown_seconds: int
    max_concurrent: int

    def require_enabled_language(self, language: str) -> LanguageConfig:
        config = self.languages.get(language)
        if config is None or not config.is_enabled:
            raise APIError(PARAM_FORMAT_INVALID, "语言不在白名单或已禁用", 400)
        return config


_CONTROL_DEFAULTS = {
    "sandbox.cooldown_seconds": 2,
    "sandbox.judge_concurrency": 8,
}


def _parse_integer(value: Any) -> int:
    # Preserve historical integer-valued strings accepted by int(), but reject
    # booleans, fractions and out-of-range numbers.
    if isinstance(value, str):
        value = int(value)
    if (
        isinstance(value, bool) or not isinstance(value, (int, float))
        or not -(2**31) <= value <= 2**31 - 1
        or not isfinite(value) or int(value) != value
    ):
        raise ValueError("invalid integer configuration")
    return int(value)


def _integer_config(values: dict[str, Any], key: str) -> int:
    try:
        return _parse_integer(values.get(key, _CONTROL_DEFAULTS[key]))
    except (ValueError, TypeError, OverflowError) as exc:
        raise APIError(SYSTEM_INTERNAL_ERROR, "语言执行环境配置不合法", 500) from exc


def validate_sandbox_control(key: str, value: Any) -> None:
    """通用配置编辑不得写入会使判题快照失效的频控配置值。"""
    if key in _CONTROL_DEFAULTS:
        try:
            _parse_integer(value)
        except (ValueError, TypeError, OverflowError) as exc:
            raise APIError(PARAM_FORMAT_INVALID, "判题频控配置须为有效整数", 400) from exc


async def load_sandbox_snapshot(service: ConfigService) -> SandboxSnapshot:
    """优先读取 Redis；无效配置回源并仅用校验通过的 DB 快照修复缓存。"""
    snapshot: SandboxSnapshot | None = None

    def validate(values: dict[str, Any]) -> None:
        nonlocal snapshot
        snapshot = SandboxSnapshot(
            languages=parse_language_configs(values.get(LANGUAGE_CONFIG_KEY)),
            cooldown_seconds=_integer_config(values, "sandbox.cooldown_seconds"),
            max_concurrent=_integer_config(values, "sandbox.judge_concurrency"),
        )

    await service.get_category_configs(LANGUAGE_CONFIG_CATEGORY, validate=validate)
    assert snapshot is not None  # every successful read must pass its validator
    return snapshot


async def load_sandbox_concurrency(service: ConfigService) -> int:
    """巡检仅需并发上限；不因单个语言配置无效使待派发队列永久停滞。"""
    concurrency: int | None = None

    def validate(values: dict[str, Any]) -> None:
        nonlocal concurrency
        concurrency = _integer_config(values, "sandbox.judge_concurrency")

    await service.get_category_configs(LANGUAGE_CONFIG_CATEGORY, validate=validate)
    assert concurrency is not None
    return max(1, concurrency)
