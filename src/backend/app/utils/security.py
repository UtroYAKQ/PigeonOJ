"""安全工具：密码哈希（bcrypt）、会话 Token 生成与哈希存储。

安全规则（docs/architecture.md）：密码、会话 Token 哈希存储，不存明文。
"""
from __future__ import annotations

import hashlib
import secrets
from unicodedata import normalize

import bcrypt

# 不存在的账号也执行一次 bcrypt，消除「账号是否存在」的时间侧信道
DUMMY_PASSWORD_HASH = bcrypt.hashpw(
    b"pigeonoj-dummy-password", bcrypt.gensalt()
).decode("utf-8")


# 版本标记与 bcrypt 原生 $2... 前缀区分；原有密码必须继续按原文字节验证。
_NFC_HASH_PREFIX = "$nfc$"


def hash_password(password: str) -> str:
    """新密码采用 NFC 规范化后 bcrypt 哈希（自动加盐、带版本标记）。"""
    encoded = normalize("NFC", password).encode("utf-8")
    return _NFC_HASH_PREFIX + bcrypt.hashpw(encoded, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """按哈希版本校验；旧账户保留原文字节语义，不尝试多个密码变体。"""
    try:
        if password_hash.startswith(_NFC_HASH_PREFIX):
            password = normalize("NFC", password)
            password_hash = password_hash.removeprefix(_NFC_HASH_PREFIX)
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def generate_token() -> str:
    """生成会话 Token（32 字节随机，URL 安全）。"""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """会话 Token 的 SHA-256 哈希（入库 / Redis key 使用，不存明文）。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
