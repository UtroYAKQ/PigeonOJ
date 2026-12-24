"""Windows 一键启动的对象存储步骤。旧容器优先，绝不将旧卷挂到 RustFS。"""
import asyncio
import os
import subprocess

from app.settings.config import get_settings
from scripts.check_storage import wait_for_storage


def start_local_storage() -> None:
    settings = get_settings()
    host, port = settings.s3_address
    if settings.s3_provider == "external" or host not in ("localhost", "127.0.0.1") or port != 9000:
        return

    containers = subprocess.check_output(
        ["docker", "ps", "-a", "--format", "{{.Names}}"], text=True
    ).splitlines()
    for name in ("pigeonoj-minio", "pigeonoj-rustfs"):
        if name in containers:
            subprocess.run(["docker", "start", name], check=True)
            return

    volumes = subprocess.check_output(
        ["docker", "volume", "ls", "--format", "{{.Name}}"], text=True
    ).splitlines()
    if settings.s3_provider == "minio" or {"miniodata", "pigeonoj_miniodata"}.intersection(volumes):
        raise SystemExit("检测到旧 MinIO 配置或数据卷。请先恢复原容器，或设置 S3_PROVIDER=external。")

    subprocess.run(
        [
            "docker", "run", "-d", "--name", "pigeonoj-rustfs",
            "-e", "RUSTFS_ACCESS_KEY", "-e", "RUSTFS_SECRET_KEY", "-e", "RUSTFS_REGION",
            "-e", "RUSTFS_CONSOLE_ENABLE=false", "-p", "127.0.0.1:9000:9000",
            "-v", "rustfsdata:/data", "rustfs/rustfs:1.1.0",
        ],
        env={
            **os.environ,
            "RUSTFS_ACCESS_KEY": settings.s3_access_key,
            "RUSTFS_SECRET_KEY": settings.s3_secret_key,
            "RUSTFS_REGION": settings.s3_region,
        },
        check=True,
    )


if __name__ == "__main__":
    start_local_storage()
    asyncio.run(wait_for_storage())
    print("S3 is ready")
