"""宿主机与后端容器资源采集：直接读 /proc 与 cgroup v2 文件，无第三方依赖。

口径说明（为什么不用 psutil）：
- 容器共享宿主 `/proc`，`/proc/stat` / `/proc/meminfo` 反映的是**宿主机**；
- 后端容器自身占用必须读 cgroup v2（`cpu.stat` / `memory.current`），
  两条口径分开采集，避免把「容器占 12%」误标成「整机占 12%」。
- 非 Linux（本地 Windows 开发）文件不存在，全部返回 `None`，管理页降级为「未采集」。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_HOST_PROC = Path("/proc")
_CGROUP_ROOT = Path("/sys/fs/cgroup")


@dataclass(frozen=True)
class HostCpuTimes:
    """宿主 CPU 累计时间（USER_HZ 秒）：total 为全部字段之和，idle 含 iowait。"""

    total: float
    idle: float


@dataclass(frozen=True)
class HostMemory:
    total_bytes: int
    available_bytes: int


@dataclass(frozen=True)
class CgroupCpu:
    """容器 CPU 累计用量（微秒）与配额核数（cpu.max 换算）。"""

    usage_usec: int
    quota_cores: float


@dataclass(frozen=True)
class CgroupMemory:
    current_bytes: int
    limit_bytes: int | None


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def read_host_cpu_times() -> HostCpuTimes | None:
    text = _read_text(_HOST_PROC / "stat")
    if not text:
        return None
    for line in text.splitlines():
        if not line.startswith("cpu "):
            continue
        values: list[float] = []
        for raw in line.split()[1:]:
            try:
                values.append(float(raw))
            except ValueError:
                break
        if len(values) < 4:
            return None
        # user nice system idle iowait irq softirq steal ...
        idle = values[3] + (values[4] if len(values) > 4 else 0.0)
        return HostCpuTimes(total=sum(values), idle=idle)
    return None


def read_host_memory() -> HostMemory | None:
    text = _read_text(_HOST_PROC / "meminfo")
    if not text:
        return None
    fields: dict[str, int] = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if not parts:
            continue
        try:
            fields[key.strip()] = int(parts[0]) * 1024
        except ValueError:
            continue
    total = fields.get("MemTotal")
    available = fields.get("MemAvailable")
    if available is None:
        available = (
            fields.get("MemFree", 0)
            + fields.get("Buffers", 0)
            + fields.get("Cached", 0)
        )
    if total is None:
        return None
    return HostMemory(total_bytes=total, available_bytes=min(available, total))


def read_loadavg() -> tuple[float, float, float] | None:
    text = _read_text(_HOST_PROC / "loadavg")
    if not text:
        return None
    parts = text.split()
    if len(parts) < 3:
        return None
    try:
        return float(parts[0]), float(parts[1]), float(parts[2])
    except ValueError:
        return None


def read_cgroup_cpu() -> CgroupCpu | None:
    text = _read_text(_CGROUP_ROOT / "cpu.stat")
    if not text:
        return None
    usage_usec: int | None = None
    for line in text.splitlines():
        if line.startswith("usage_usec "):
            try:
                usage_usec = int(line.split()[1])
            except (IndexError, ValueError):
                return None
            break
    if usage_usec is None:
        return None
    return CgroupCpu(usage_usec=usage_usec, quota_cores=_read_cgroup_quota_cores())


def _read_cgroup_quota_cores() -> float:
    """cpu.max 形如 `50000 100000`（50% 单核）或 `max 100000`（不限）。"""
    text = _read_text(_CGROUP_ROOT / "cpu.max")
    if text:
        parts = text.split()
        if parts and parts[0] != "max":
            try:
                quota = float(parts[0])
                period = float(parts[1]) if len(parts) > 1 else 100000.0
                if quota > 0 and period > 0:
                    return max(0.01, quota / period)
            except ValueError:
                pass
    return float(os.cpu_count() or 1)


def read_cgroup_memory() -> CgroupMemory | None:
    text = _read_text(_CGROUP_ROOT / "memory.current")
    if not text:
        return None
    try:
        current = int(text.strip())
    except ValueError:
        return None
    limit_text = _read_text(_CGROUP_ROOT / "memory.max")
    limit: int | None = None
    if limit_text:
        raw = limit_text.strip()
        if raw != "max":
            try:
                limit = int(raw)
            except ValueError:
                limit = None
    return CgroupMemory(current_bytes=current, limit_bytes=limit)


def read_process_usage() -> tuple[int | None, int | None]:
    """当前进程 RSS（字节）与线程数；不可用时返回 (None, None)。"""
    text = _read_text(_HOST_PROC / "self" / "status")
    if not text:
        return None, None
    rss: int | None = None
    threads: int | None = None
    for line in text.splitlines():
        if line.startswith("VmRSS:"):
            parts = line.split()
            if len(parts) > 1:
                try:
                    rss = int(parts[1]) * 1024
                except ValueError:
                    rss = None
        elif line.startswith("Threads:"):
            parts = line.split()
            if len(parts) > 1:
                try:
                    threads = int(parts[1])
                except ValueError:
                    threads = None
    return rss, threads