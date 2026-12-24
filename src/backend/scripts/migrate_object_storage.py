"""S3 桶迁移。仅复制当前对象，不删除任何对象。操作步骤见 docs/operations.md §7。"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import os
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from itertools import batched
from tempfile import SpooledTemporaryFile
from typing import Any
from urllib.parse import urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

_HEADERS = (
    "ContentType", "CacheControl", "ContentDisposition", "ContentEncoding",
    "ContentLanguage", "Expires", "Metadata",
)
_BLOB = re.compile(r"blobs/(?:public|private|inbox)/([a-f0-9]{64})")


@dataclass
class Bucket:
    client: Any
    name: str

    @classmethod
    def from_env(cls, prefix: str) -> Bucket:
        def required(key: str) -> str:
            value = os.getenv(prefix + key)
            if not value or not value.strip():
                raise ValueError(f"缺少 {prefix}{key}")
            return value

        url = required("URL")
        parsed = urlsplit(url)
        if (
            parsed.scheme not in ("https", "http") or not parsed.hostname
            or parsed.username is not None or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment
        ):
            raise ValueError(f"{prefix}URL 需要完整的 HTTP(S) 端点，不含凭证或路径")
        return cls(
            boto3.client(
                "s3", endpoint_url=url.rstrip("/"),
                region_name=os.getenv(prefix + "REGION", "us-east-1"),
                aws_access_key_id=required("ACCESS_KEY"),
                aws_secret_access_key=required("SECRET_KEY"),
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": os.getenv(prefix + "ADDRESSING_STYLE", "path")},
                    connect_timeout=5, read_timeout=60,
                    retries={"mode": "standard", "total_max_attempts": 4},
                ),
            ),
            required("BUCKET"),
        )

    def inventory(self) -> dict[str, int]:
        pages = self.client.get_paginator("list_objects_v2").paginate(Bucket=self.name)
        return {obj["Key"]: obj["Size"] for page in pages for obj in page.get("Contents", [])}

    def fingerprint(self, key: str, output=None) -> tuple[str, dict]:
        result = self.client.get_object(Bucket=self.name, Key=key)
        digest = hashlib.sha256()
        with closing(result["Body"]) as body:
            while chunk := body.read(1024 * 1024):
                digest.update(chunk)
                if output is not None:
                    output.write(chunk)
        return digest.hexdigest(), {h: result[h] for h in _HEADERS if h in result}


async def db_references() -> set[str]:
    from sqlalchemy import text

    from app.core.database import SessionLocal, engine
    from app.services.storage_maintenance import scan_referenced_keys

    try:
        async with SessionLocal() as db:
            await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            return await scan_referenced_keys(db, strict=True)
    finally:
        await engine.dispose()


def migrate(source: Bucket, target: Bucket, action: str, workers: int, check_db: bool) -> bool:
    if action not in ("check", "copy", "sync", "verify"):
        raise ValueError("未知迁移操作")
    if source.name == target.name and source.client.meta.endpoint_url == target.client.meta.endpoint_url:
        raise ValueError("源桶和目标桶相同")
    original, existing = source.inventory(), target.inventory()
    extra = existing.keys() - original.keys()
    missing = original.keys() - existing.keys()
    print(f"source={len(original)} bytes={sum(original.values())} target={len(existing)} "
          f"missing={len(missing)} extra={len(extra)}")
    for key in sorted(extra)[:10]:
        print(f"extra: {key!r}")
    if not original:
        raise ValueError("源桶为空，请核对配置")
    if action == "check":
        return True

    def process(key: str) -> str:
        if action == "copy" and key in existing:
            return "skipped"
        if action == "verify" and key not in existing:
            return "missing"
        with SpooledTemporaryFile(max_size=8 * 1024 * 1024) as buf:
            digest, headers = source.fingerprint(key, None if action == "verify" else buf)
            match = _BLOB.fullmatch(key)
            if match and match[1] != digest:
                return "invalid_source_digest"
            if key in existing:
                if (digest, headers) == target.fingerprint(key):
                    return "matched"
                if action != "sync":
                    return "mismatch"
            buf.seek(0)
            # copy 只补缺，sync 允许刷新同名对象。两种模式都不删除目标多余对象。
            condition = {} if key in existing else {"IfNoneMatch": "*"}
            target.client.put_object(Bucket=target.name, Key=key, Body=buf, **headers, **condition)
            return "written"

    counts = Counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # Python 3.12 的 map 会一次性提交整个迭代器，分批避免大量待处理任务。
        processed = 0
        for batch in batched(original, 1000):
            for key, status in zip(batch, pool.map(process, batch)):
                counts[status] += 1
                if status in ("missing", "mismatch", "invalid_source_digest") and counts[status] <= 10:
                    print(f"{status}: {key!r}")
            processed += len(batch)
            if processed < len(original):
                print(f"{processed}/{len(original)}", flush=True)
    print(dict(counts))
    if action != "verify":
        return not counts["invalid_source_digest"]
    valid = not extra and counts["matched"] == len(original)
    if check_db:
        refs = asyncio.run(db_references())
        unresolved = refs - existing.keys()
        print(f"db_blob_refs={len(refs)} unresolved={len(unresolved)}")
        for key in sorted(unresolved)[:10]:
            print(f"unresolved: {key!r}")
        valid = valid and not unresolved
    return valid


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "copy", "sync", "verify"])
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check-db", action="store_true", help="verify 时检查当前应用数据库的 blob 引用")
    args = parser.parse_args()
    if not 1 <= args.workers <= 32 or (args.check_db and args.action != "verify"):
        parser.error("workers 取 1–32，只有 verify 可使用 --check-db")
    try:
        ok = migrate(Bucket.from_env("SOURCE_S3_"), Bucket.from_env("TARGET_S3_"),
                     args.action, args.workers, args.check_db)
    except ClientError as exc:
        parser.exit(1, f"S3 {exc.operation_name}: {exc.response['Error']['Code']}\n")
    except BotoCoreError as exc:
        parser.exit(1, f"S3 请求失败: {type(exc).__name__}\n")
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    if not ok:
        parser.exit(1, "校验失败，请勿切换存储。\n")


if __name__ == "__main__":
    main()
