"""Fresh, single-host PigeonOJ installation using the existing Compose stack."""
from __future__ import annotations

import argparse
import errno
import fcntl
import getpass
import hashlib
import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PROJECT = "pigeonoj-single"
NODE_ID = "pigeonoj-single-local"
ENV_FILE = ROOT / ".env"
DATA = ROOT / ".docker-data"
MARKER = DATA / "single-install.json"
GIB = 1024**3


class InstallError(Exception):
    pass


def say(message: str = "") -> None:
    print(message, flush=True)


def heading(title: str) -> None:
    say(f"\n[ {title} ]")


def detect_host() -> str:
    # UDP connect selects a local route without sending a packet.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 80))
            return sock.getsockname()[0]
    except OSError:
        return "localhost"


def port_number(value: str) -> int:
    if not value.isascii() or not value.isdecimal() or not 1 <= int(value) <= 65535:
        raise argparse.ArgumentTypeError("端口须为 1–65535 的整数")
    return int(value)


def normalize_origin(value: str) -> str:
    try:
        parsed = urlsplit(value.strip())
        host = parsed.hostname or ""
        port = parsed.port
        if (parsed.scheme not in {"http", "https"} or not host or parsed.username is not None
                or parsed.password is not None or parsed.path not in {"", "/"}
                or parsed.query or parsed.fragment or port == 0 or parsed.netloc.endswith(":")):
            raise ValueError
        # IPv4 and ASCII DNS names (including localhost); no credentials,
        # shell/dotenv metacharacters, or wildcard origins.
        try:
            ipaddress.IPv4Address(host)
        except ValueError:
            if len(host) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                                          for label in host.split(".")):
                raise ValueError from None
            if all(ch.isdigit() or ch == "." for ch in host):
                raise ValueError from None
        if port == (443 if parsed.scheme == "https" else 80):
            port = None
        return f"{parsed.scheme}://{host}" + (f":{port}" if port is not None else "")
    except (ValueError, UnicodeError):
        raise InstallError("访问地址须为 http://IP:端口 或 https://域名，不含路径、参数或凭证") from None


def ipv4(value: str) -> str:
    try:
        return str(ipaddress.IPv4Address(value))
    except ValueError:
        raise InstallError("监听地址须为有效 IPv4 地址，例如 127.0.0.1 或 0.0.0.0") from None


def choose_access(args: argparse.Namespace, *, interactive: bool) -> tuple[str, int, str]:
    port = args.port or 8080
    origin = args.origin or f"http://{detect_host()}:{port}"
    if interactive and args.origin is None:
        origin = input(f"访问地址（IP 或完整 URL）[{origin}]: ").strip() or origin
        if "://" not in origin:
            origin = f"http://{origin}:{port}" if ":" not in origin else f"http://{origin}"
    origin = normalize_origin(origin)
    parsed = urlsplit(origin)
    if args.port is None and parsed.scheme == "http":
        port = parsed.port or 80
    bind = ipv4(args.bind or ("127.0.0.1" if parsed.scheme == "https" or parsed.hostname in {
        "localhost", "127.0.0.1"
    } else "0.0.0.0"))
    return origin, port, bind


def local_url(port: int, bind: str) -> str:
    return f"http://{'127.0.0.1' if bind == '0.0.0.0' else bind}:{port}"


def build_env(origin: str, port: int, bind: str) -> dict[str, str]:
    origins = json.dumps(sorted({origin, local_url(port, bind), f"http://localhost:{port}"}), separators=(",", ":"))
    token = secrets.token_hex(32)
    return {
        "ENVIRONMENT": "production", "SECRET_KEY": secrets.token_hex(32),
        "POSTGRES_USER": "pigeonoj", "POSTGRES_PASSWORD": secrets.token_hex(32), "POSTGRES_DB": "pigeonoj",
        "S3_PROVIDER": "rustfs", "S3_ACCESS_KEY": secrets.token_hex(10), "S3_SECRET_KEY": secrets.token_hex(20),
        "S3_BUCKET": "pigeonoj", "S3_SECURE": "false", "S3_AUTO_CREATE_BUCKET": "true",
        "CORS_ORIGINS": origins, "STORAGE_PUBLIC_ORIGINS": origins,
        "JUDGE_INTERNAL_TOKEN": secrets.token_hex(32), "JUDGE_GATEWAY_TOKENS": token,
        "JUDGE_GRPC_PORT": "50051", "JUDGE_GRPC_HOST": "0.0.0.0", "JUDGE_GRPC_PUBLISH_HOST": "127.0.0.1",
        "API_WORKERS": "2", "SERVER_TOKEN": token, "SERVER_ADDRESS": "gateway:50051", "SERVER_TLS": "false",
        "JUDGE_NODE_ID": NODE_ID, "JUDGE_NODE_NAME": "Local-judge", "JUDGE_NODE_CAPACITY": "1",
        "JUDGE_CASE_PARALLEL": "1", "JUDGE_NODE_MEM_LIMIT": "4g", "JUDGE_ISOLATE_BOX_POOL": "4",
        "JUDGE_ISOLATE_BOX_ID_BASE": "0", "JUDGE_ADMIN_PORT": "0",
        # The overlay replaces these two paths with isolated named volumes.
        "NODE_WORKSPACE_DIR": "../.docker-data/single-node-work", "NODE_CACHE_DIR": "../.docker-data/single-node-cache",
        "PIGEONOJ_WEB_PORT": str(port), "PIGEONOJ_WEB_BIND": bind,
    }


def env_text(values: dict[str, str]) -> str:
    return "# Generated by install.sh. Keep private; do not commit.\n" + "".join(f"{k}={v}\n" for k, v in values.items())


def exclusive_write(path: Path, data: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())


def env_hash() -> str:
    return hashlib.sha256(ENV_FILE.read_bytes()).hexdigest()


def safe_env() -> dict[str, str]:
    # Environment variables override --env-file in Compose. An unrelated shell
    # must not replace installer-generated credentials or select other projects.
    blocked = ("POSTGRES_", "S3_", "MINIO_", "JUDGE_", "BOOTSTRAP_", "NODE_", "SERVER_", "COMPOSE_", "PIGEONOJ_")
    exact = {"ENVIRONMENT", "SECRET_KEY", "CORS_ORIGINS", "STORAGE_PUBLIC_ORIGINS", "API_WORKERS",
             "DATABASE_URL", "REDIS_URL", "DB_POOL_SIZE", "DB_MAX_OVERFLOW", "GATEWAY_DB_POOL_SIZE",
             "GATEWAY_DB_MAX_OVERFLOW", "SCHEDULER_DB_POOL_SIZE", "SCHEDULER_DB_MAX_OVERFLOW", "LOG_LEVEL"}
    return {k: v for k, v in os.environ.items() if k not in exact and not k.startswith(blocked)}


def run(command: list[str], *, capture: bool = False, payload: str | None = None, timeout: float | None = None) -> str:
    try:
        result = subprocess.run(command, cwd=ROOT, env=safe_env(), check=True, text=True,
                                input=payload, stdout=subprocess.PIPE if capture else None,
                                stderr=subprocess.PIPE if capture else None, timeout=timeout)
        return result.stdout.strip() if capture else ""
    except FileNotFoundError:
        raise InstallError(f"缺少命令 {command[0]}，请先安装 Docker Engine 和 Compose v2。") from None
    except subprocess.TimeoutExpired:
        raise InstallError("操作超时；保留已生成配置和数据，解决故障后使用 --resume。") from None
    except subprocess.CalledProcessError as exc:
        # Do not include command arguments or captured output which may contain secrets.
        raise InstallError(f"命令执行失败（退出码 {exc.returncode}）；请查看上方日志或 Compose 状态。") from None


def compose(*args: str, capture: bool = False, payload: str | None = None, timeout: float | None = None) -> str:
    command = ["docker", "compose", "--env-file", str(ENV_FILE), "-p", PROJECT,
               "-f", "docker/docker-compose.yml", "-f", "docker/docker-compose-single.yml", *args]
    return run(command, capture=capture, payload=payload, timeout=timeout)


def preflight(resume: bool) -> None:
    if sys.platform != "linux":
        raise InstallError("需要 Linux 宿主机；Windows Server 请使用 Linux 虚拟机。")
    docker_host = os.environ.get("DOCKER_HOST", "")
    if docker_host and not docker_host.startswith("unix://"):
        raise InstallError("不允许通过远程 Docker 引擎执行单机安装。")
    context_host = run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], capture=True)
    if not context_host.startswith("unix://"):
        raise InstallError("当前 Docker context 不是本机 Unix socket，请切换到本机引擎。")
    version = run(["docker", "compose", "version", "--short"], capture=True)
    match = re.match(r"v?(\d+)\.(\d+)\.(\d+)", version)
    if not match or tuple(map(int, match.groups())) < (2, 24, 4):
        raise InstallError("需要 Docker Compose v2.24.4 或更高版本（include 与 !override 支持）。")
    info = json.loads(run(["docker", "info", "--format", "{{json .}}"], capture=True, timeout=20))
    if info.get("OSType") != "linux" or str(info.get("CgroupVersion")) != "2":
        raise InstallError("Docker 必须是 Linux 容器引擎且宿主机使用 cgroup v2。")
    if any("rootless" in str(option).lower() for option in info.get("SecurityOptions") or []):
        raise InstallError("isolate 判题需要支持 privileged 的 rootful Docker，不能使用 rootless 模式。")
    memory = int(info.get("MemTotal") or 0)
    if memory and memory < 3 * GIB:
        raise InstallError("本机至少需约 4 GiB 内存才能编译并运行整套服务。")
    if memory and memory < 8 * GIB:
        say("! 内存不足 8 GiB，构建或判题高峰可能 OOM；建议扩容或配置 swap。")
    # isolate's host cgroup/box IDs are shared; never start alongside another
    # installation's judge node, even if it uses an independent Compose project.
    for line in run(["docker", "ps", "--format", '{{.Image}}|{{.Label "com.docker.compose.service"}}|{{.Label "com.docker.compose.project"}}'], capture=True).splitlines():
        image, service, project = line.split("|", 2)
        if (service == "judge-node" or image.startswith("pigeonoj/judge-node")) and (not resume or project != PROJECT):
            raise InstallError("发现其他正在运行的 PigeonOJ 判题节点，拒绝复用宿主 isolate box。")
    if not resume:
        for command in (["docker", "ps", "-a", "-q"], ["docker", "volume", "ls", "-q"], ["docker", "network", "ls", "-q"]):
            if run([*command, "--filter", f"label=com.docker.compose.project={PROJECT}"], capture=True):
                raise InstallError(f"已有 {PROJECT} 项目容器、卷或网络；不会覆盖。")
    say(f"✓ Linux Docker / cgroup v2 / Compose {version}")


def check_port(port: int, bind: str) -> None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind((bind, port))
    except OSError as exc:
        if exc.errno in {errno.EADDRINUSE, errno.EADDRNOTAVAIL}:
            raise InstallError(f"Web 地址 {bind}:{port} 已被占用或不存在，请换一个监听地址/端口。") from None
        if exc.errno != errno.EACCES:
            raise
        say("! 当前用户不能直接探测低端口；Docker 启动时仍会检查端口。")


def admin_input(email: str | None) -> tuple[str, str]:
    email = (email or input("管理员邮箱: ")).strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[a-zA-Z]{2,63}", email) or len(email) > 254:
        raise InstallError("请填写有效的管理员邮箱。")
    if not sys.stdin.isatty():
        raise InstallError("请在交互式终端运行安装器，以安全输入管理员密码。")
    password = unicodedata.normalize("NFC", getpass.getpass("管理员密码（至少 12 字符，不回显）: "))
    confirm = unicodedata.normalize("NFC", getpass.getpass("再次输入密码: "))
    if password != confirm or len(password) < 12 or len(password.encode("utf-8")) > 72:
        raise InstallError("密码应一致、至少 12 字符，并且不超过 72 个 UTF-8 字节。")
    return email, password


BOOTSTRAP = """
import asyncio, json, os, sys
from sqlalchemy import select
from app.core.database import SessionLocal
from app.models.user import User, UserRole, Role
from scripts.bootstrap_admin import main
credentials = json.load(sys.stdin)
os.environ['BOOTSTRAP_ADMIN_EMAIL'] = credentials['email']
os.environ['BOOTSTRAP_ADMIN_NICKNAME'] = 'Administrator'
os.environ['BOOTSTRAP_ADMIN_PASSWORD'] = credentials['password']
async def bootstrap():
    await main()
    async with SessionLocal() as db:
        result = await db.scalar(select(User.id).join(UserRole, UserRole.user_id == User.id).join(Role, Role.id == UserRole.role_id).where(User.email == credentials['email'], Role.code == 'admin', UserRole.scope == 'global'))
        if result is None:
            raise SystemExit('管理员角色验证失败')
asyncio.run(bootstrap())
"""
# Fixed, trusted smoke only; application code executes inside the existing
# isolate worker. Fresh install has no live contestant data. 900 is reserved
# for integration tests, outside the installed node's 0–3 box range.
SANDBOX_SMOKE = """
from executor import IsolateExecutor, JudgeWorker, JudgeCase, ResourceLimits
from tempfile import TemporaryDirectory
with TemporaryDirectory(dir='/workspace', prefix='install-smoke-') as root:
    worker = JudgeWorker(IsolateExecutor(pool_size=2, box_id_base=900), root)
    try:
        worker.start()
        case = JudgeCase('cpp17', b'#include <iostream>\\nint main(){std::cout << 42 << "\\\\n";}\\n', stdin=b'', expected_stdout=b'42\\n', limits=ResourceLimits(time_limit_ms=2000, memory_limit_mb=256, output_limit_kb=64))
        result = worker.execute_cases([case], compile_limits=ResourceLimits(time_limit_ms=20000, memory_limit_mb=512, output_limit_kb=1024))[0]
        if result.status != 'accepted' or result.stdout != b'42\\n':
            raise SystemExit('isolate 实际编译与运行验证失败')
        print('isolate C++17 smoke: AC')
    finally:
        worker.close()
"""


def wait_http(port: int, bind: str) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base = local_url(port, bind)
    for _ in range(30):
        try:
            for path in ("/health", "/api/v1/site-config"):
                with opener.open(base + path, timeout=4) as response:
                    if json.load(response).get("code") != 0:
                        raise ValueError
            with opener.open(base + "/", timeout=4) as response:
                if '<div id="app"' not in response.read(512_000).decode("utf-8", "replace"):
                    raise ValueError
            return
        except (OSError, ValueError):
            time.sleep(2)
    raise InstallError("Web 或 API 健康检查未通过；未标记完成。")


def wait_node() -> None:
    key = f"sandbox:node:{NODE_ID}"
    for _ in range(30):
        raw = compose("exec", "-T", "redis", "redis-cli", "--raw", "GET", key, capture=True, timeout=10)
        try:
            value = json.loads(raw)
            if value.get("id") == NODE_ID and value.get("status") == "online" and value.get("capacity") == 1:
                ttl = int(compose("exec", "-T", "redis", "redis-cli", "TTL", key, capture=True, timeout=10))
                if ttl > 0:
                    return
        except (TypeError, ValueError, AttributeError):
            pass
        time.sleep(2)
    raise InstallError("判题节点没有新鲜心跳；请检查 judge-node / gateway 日志。")


def show_configuration(origin: str, port: int, bind: str, email: str) -> None:
    heading("PigeonOJ · 单机安装")
    say("部署类型       全套单机 / Docker Compose")
    say(f"访问地址       {origin}")
    say(f"本地入口       {local_url(port, bind)}")
    say(f"Web 监听       {bind}:{port}")
    say(f"管理员         {email}")
    say("对象存储       RustFS")
    say("判题节点       同机 / 1 任务并发 / isolate")
    say("内部服务       PostgreSQL · Redis · Gateway · Scheduler")
    say("密钥与令牌     安装时独立随机生成")
    say("公开端口       仅 Web；数据库与判题网关均不对宿主机发布")
    if urlsplit(origin).scheme == "https":
        say("! HTTPS 域名需要预先配置 TLS 反向代理，本脚本不管理证书。")
    elif bind != "127.0.0.1":
        say("! HTTP 适用于本地/可信局域网；公网正式使用请加 HTTPS 反向代理。")
    if urlsplit(origin).scheme == "http" and (urlsplit(origin).port or 80) != port:
        say("! 对外访问端口与本地端口不同，需要自行配置反向代理或端口映射。")


def install(args: argparse.Namespace) -> None:
    if DATA.is_symlink() or MARKER.is_symlink() or ENV_FILE.is_symlink():
        raise InstallError("发现配置或数据路径为符号链接，拒绝覆盖已有安装。")
    if args.resume:
        if not MARKER.is_file() or not ENV_FILE.is_file():
            raise InstallError("找不到本脚本创建的安装记录，不能 resume。")
        marker = json.loads(MARKER.read_text(encoding="utf-8"))
        if marker.get("project") != PROJECT or marker.get("root") != str(ROOT) or marker.get("env_sha256") != env_hash():
            raise InstallError("安装记录或配置发生变化，拒绝自动恢复。")
        if marker.get("complete"):
            raise InstallError("该安装已经完成。此命令只用于首次安装，不用于升级。")
        origin, port, bind = marker["origin"], marker["port"], marker["bind"]
        if args.origin or args.bind or args.admin_email or args.port is not None:
            raise InstallError("resume 使用原安装配置，不接受新的访问地址、端口或管理员邮箱。")
        email, password = admin_input(marker["email"])
    else:
        if os.path.lexists(ENV_FILE) or os.path.lexists(MARKER):
            raise InstallError("检测到已有 .env 或安装记录；不会覆盖。失败的本脚本安装可使用 --resume。")
        origin, port, bind = choose_access(args, interactive=sys.stdin.isatty())
        email, password = admin_input(args.admin_email)
    show_configuration(origin, port, bind, email)
    if input("确认在当前 Linux 主机安装（输入 yes）: ").strip().lower() != "yes":
        raise InstallError("已取消，没有启动任何服务。")
    heading("01 / 07 · 环境检查")
    preflight(args.resume)
    if not args.resume:
        check_port(port, bind)
    DATA.mkdir(mode=0o700, exist_ok=True)
    with os.fdopen(os.open(DATA / "single-install.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise InstallError("已有安装过程正在运行。") from None
        # Recheck after lock acquisition; do not overwrite another invocation.
        heading("02 / 07 · 安全配置")
        if not args.resume:
            if MARKER.exists() or os.path.lexists(ENV_FILE):
                raise InstallError("安装配置已存在，拒绝覆盖。")
            exclusive_write(ENV_FILE, env_text(build_env(origin, port, bind)))
            marker = {"project": PROJECT, "root": str(ROOT), "origin": origin, "port": port, "bind": bind,
                      "email": email, "env_sha256": env_hash(), "complete": False}
            exclusive_write(MARKER, json.dumps(marker, ensure_ascii=False) + "\n")
        else:
            current_marker = json.loads(MARKER.read_text(encoding="utf-8"))
            if current_marker != marker or env_hash() != marker["env_sha256"]:
                raise InstallError("安装状态或配置在等待安装锁期间被修改。")
        compose("config", "--quiet")
        say("✓ 配置有效，凭据保存在权限为 600 的 .env；管理员密码不写入文件。")
        heading("03 / 07 · 构建镜像")
        compose("pull", "db", "redis", "rustfs")
        compose("build", "migrate", "frontend", "judge-node")
        heading("04 / 07 · 数据库迁移")
        compose("up", "-d", "--no-build", "--wait", "--wait-timeout", "180", "db", "redis", "rustfs")
        compose("up", "-d", "--no-build", "--no-deps", "migrate")
        compose("wait", "migrate", timeout=600)
        cid = compose("ps", "-a", "-q", "migrate", capture=True)
        if not cid or run(["docker", "inspect", "--format", "{{.State.Status}}:{{.State.ExitCode}}", cid], capture=True) != "exited:0":
            raise InstallError("数据库迁移不成功，拒绝对外启动 Web。")
        say("✓ 数据库及存储初始化完成")
        heading("05 / 07 · 验证判题沙箱")
        compose("run", "--rm", "--no-deps", "-T", "judge-node", "python3.12", "-c", SANDBOX_SMOKE, timeout=180)
        heading("06 / 07 · 创建管理员 / 启动服务")
        compose("up", "-d", "--no-build", "--no-deps", "--wait", "--wait-timeout", "180", "backend", "gateway", "scheduler")
        compose("exec", "-T", "backend", "python", "-c", BOOTSTRAP,
                payload=json.dumps({"email": email, "password": password}), timeout=60)
        compose("up", "-d", "--no-build", "--no-deps", "--wait", "--wait-timeout", "180", "frontend", "judge-node")
        heading("07 / 07 · 健康检查")
        wait_http(port, bind)
        say("✓ Web 首页与 API 健康")
        wait_node()
        say("✓ 同机判题节点已注册、心跳正常")
        marker["complete"] = True
        # Only our own marker is updated; no data/credentials are overwritten.
        temp = DATA / f"single-install-{secrets.token_hex(6)}.tmp"
        exclusive_write(temp, json.dumps(marker, ensure_ascii=False) + "\n")
        os.replace(temp, MARKER)
        heading("安装完成")
        say(f"访问地址: {origin}")
        say(f"管理员:   {email}")
        say(f"本地验证: {local_url(port, bind)}")
        say("提示：公网域名 / HTTPS 入口需自行完成 DNS 和 TLS 反向代理。")
        say("数据已持久化。重启 / 停止请使用文档中的同一 Compose 项目，勿删除卷。")


def main() -> int:
    parser = argparse.ArgumentParser(description="PigeonOJ Linux 单机首次安装（域名可选）")
    parser.add_argument("--resume", action="store_true", help="继续本脚本未完成的原安装；不是升级")
    parser.add_argument("--origin", help="访问站点源，如 http://192.168.1.10:8080 或 https://oj.example.org")
    parser.add_argument("--port", type=port_number, help="宿主机 Web 端口（默认 8080；显式 HTTP 源可指定）")
    parser.add_argument("--bind", help="Web 监听 IPv4（本机/HTTPS 代理默认回环，其余默认 0.0.0.0）")
    parser.add_argument("--admin-email", help="管理员邮箱；密码始终交互式输入")
    try:
        install(parser.parse_args())
    except (InstallError, OSError, ValueError, KeyboardInterrupt, EOFError) as exc:
        say(f"\n安装未完成：{exc or '已中止'}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
