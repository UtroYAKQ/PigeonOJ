"""后端错误消息 i18n：按请求 Accept-Language 在异常处理出口翻译信封 message。

约定（docs/contracts.md §1）：
- 业务代码继续抛中文消息（APIError / 校验器 ValueError），零改动；
- 本模块在全局异常处理器出口查「中文原文 → 英文」目录翻译，未命中原样返回（回退中文）；
- 仅两种语言：zh-CN（默认）/ en-US；错误码 code 不受语言影响。

翻译目录外置在 app/core/locales/en-US.json（messages / templates 两段），
代码只保留语言协商与查表逻辑；新增文案改 JSON 即可。
"""
from __future__ import annotations

import json
from pathlib import Path

ZH_CN = "zh-CN"
EN_US = "en-US"
_LOCALES_DIR = Path(__file__).with_name("locales")
_CATALOG_PATH = _LOCALES_DIR / f"{EN_US}.json"


def resolve_locale(accept_language: str | None) -> str:
    """解析 Accept-Language 头，返回受支持语言（zh-CN / en-US）。

    按质量值（q，缺省 1.0）降序取第一个 zh* / en* 标签；都不匹配回退 zh-CN。
    形如 "en-US,en;q=0.9,zh-CN;q=0.8"。
    """
    if not accept_language:
        return ZH_CN
    entries: list[tuple[float, str]] = []
    for part in accept_language.split(","):
        piece = part.strip().split(";")
        tag = piece[0].strip().lower()
        if not tag or tag == "*":
            continue
        q = 1.0
        for param in piece[1:]:
            key, _, value = param.strip().partition("=")
            if key.strip().lower() == "q":
                try:
                    q = float(value)
                except ValueError:
                    q = 0.0
        entries.append((q, tag))
    for _q, tag in sorted(entries, key=lambda item: -item[0]):
        if tag.startswith("en"):
            return EN_US
        if tag.startswith("zh"):
            return ZH_CN
    return ZH_CN


def _load_catalog() -> tuple[dict[str, str], list[tuple[str, str, str | None, str | None]]]:
    payload = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    messages = {str(key): str(value) for key, value in payload["messages"].items()}
    templates = [
        (
            item["zh_prefix"],
            item["en_prefix"],
            item.get("zh_suffix"),
            item.get("en_suffix"),
        )
        for item in payload["templates"]
    ]
    return messages, templates


_MESSAGES, _TEMPLATE_RULES = _load_catalog()


def translate_message(message: str, locale: str) -> str:
    """英文语言下按目录把中文消息翻成英文；命中不了原样返回（回退中文）。"""
    if locale != EN_US or not message:
        return message
    exact = _MESSAGES.get(message)
    if exact:
        return exact
    for zh_prefix, en_prefix, zh_suffix, en_suffix in _TEMPLATE_RULES:
        if not message.startswith(zh_prefix):
            continue
        rest = message[len(zh_prefix):]
        if zh_suffix is None:
            return en_prefix + rest
        if rest.endswith(zh_suffix):
            return en_prefix + rest[: -len(zh_suffix)] + en_suffix
    return message