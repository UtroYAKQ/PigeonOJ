"""管理 / 运维模块请求 Schema（pydantic v2）。"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, Field, computed_field, field_validator

from app.enums import LogLevel, LoginAction, ReportAction, ReportStatus, ReportTargetType
from app.utils.request_meta import UAInfo


class LanguageRatio(BaseModel):
    language: str = Field(min_length=1, max_length=32)
    time_ratio: float = Field(gt=0, le=100, allow_inf_nan=False, strict=True)
    memory_ratio: float = Field(gt=0, le=100, allow_inf_nan=False, strict=True)


class LanguageRatiosUpdate(BaseModel):
    items: list[LanguageRatio] = Field(min_length=1, max_length=100)


class ConfigUpdateItem(BaseModel):
    id: uuid.UUID
    config_value: Any


class ConfigUpdateRequest(BaseModel):
    items: list[ConfigUpdateItem] = Field(min_length=1)


class RoleUpdateRequest(BaseModel):
    """全局角色授权（单一角色模型：一个用户恰好持有一个全局角色）。"""

    role_id: str


class StatusReasonRequest(BaseModel):
    reason: str | None = None


class FreezeRequest(BaseModel):
    """冻结请求：冻结 = 短时封禁（duration_minutes 分钟后自动恢复，1-10080；缺省 15 分钟）。"""

    reason: str | None = None
    duration_minutes: int = Field(default=15, ge=1, le=7 * 24 * 60)


class ReportHandleRequest(BaseModel):
    action: ReportAction


# ---- Response Schemas ----


class ConfigItemOut(BaseModel):
    """管理配置项输出。"""

    id: str
    category: str
    config_key: str
    config_value: Any
    description: str | None
    updated_by: str | None
    updated_at: str


class RequestLogOut(BaseModel):
    """请求日志输出（user_agent 原文 / location / device 为 extra 内 UA 解析结果）。"""

    id: str
    request_id: str
    user_id: str | None
    nickname: str | None = None
    method: str
    path: str
    status_code: int
    ip_address: str | None
    location: str | None = None
    user_agent: str | None = None
    device: UAInfo | None = None
    duration_ms: int | None
    created_at: str

    @field_validator("ip_address", mode="before")
    @classmethod
    def coerce_ip(cls, v):
        return str(v) if v is not None else None


class OnlineUserOut(BaseModel):
    """在线用户面板条目（每活跃会话一行；同设备去重下即每在线设备一个在线用户）。"""

    user_id: uuid.UUID
    nickname: str
    email: str
    avatar_url: str | None = None
    role: str | None = None
    status: str
    device_info: str | None = None
    ip_address: str | None = None
    location: str | None = None
    last_active_at: datetime
    session_created_at: datetime

    @field_validator("ip_address", mode="before")
    @classmethod
    def coerce_ip(cls, v):
        return str(v) if v is not None else None


class LoginLogOut(BaseModel):
    """登录日志输出。"""

    id: str
    user_id: str | None
    nickname: str | None = None
    email: str | None
    action: LoginAction
    ip_address: str | None
    location: str | None = None
    user_agent: str | None = None
    success: bool
    reason: str | None
    created_at: str

    @field_validator("ip_address", mode="before")
    @classmethod
    def coerce_ip(cls, v):
        return str(v) if v is not None else None


class ExceptionLogOut(BaseModel):
    """异常日志输出。"""

    id: str
    level: LogLevel
    message: str
    traceback: str | None
    request_id: str | None
    user_id: str | None
    created_at: str


class ReportOut(BaseModel):
    """举报输出。"""

    id: str
    target_type: ReportTargetType
    target_id: str
    target_summary: str | None
    reporter_id: str
    reporter_nickname: str
    reason: str
    status: ReportStatus
    handled_by: str | None
    handled_at: str | None
    created_at: str


class SandboxNodeOut(BaseModel):
    """沙箱节点状态输出。"""

    id: str
    name: str
    status: str
    channel: str
    load: float
    cpu_usage: int
    memory_usage: int
    running_tasks: int
    capacity: int
    version: str
    last_heartbeat_at: str


class SystemDependencyOut(BaseModel):
    """依赖服务探测结果（status=up 时 latency_ms 为一次往返耗时）。"""

    status: Literal["up", "down"]
    latency_ms: float | None = None


class SystemServerOut(BaseModel):
    """宿主机资源（容器共享宿主 /proc 视角；非 Linux 全部为 None）。"""

    cpu_percent: float | None = None
    memory_used_bytes: int | None = None
    memory_total_bytes: int | None = None
    memory_percent: float | None = None
    load_1: float | None = None
    load_5: float | None = None
    load_15: float | None = None


class SystemProcessOut(BaseModel):
    """后端进程 / 容器自身指标（容器口径来自 cgroup v2）。"""

    pid: int
    version: str
    uptime_seconds: int
    container_cpu_percent: float | None = None
    container_memory_bytes: int | None = None
    container_memory_limit_bytes: int | None = None
    rss_bytes: int | None = None
    threads: int | None = None
    db_checked_out: int | None = None
    db_capacity: int | None = None


class SystemServicesOut(BaseModel):
    """依赖服务健康。"""

    database: SystemDependencyOut
    redis: SystemDependencyOut
    storage: SystemDependencyOut = Field(validation_alias=AliasChoices("storage", "minio"))

    @computed_field
    @property
    def minio(self) -> SystemDependencyOut:
        """兼容升级期间仍在使用旧字段的前端。"""
        return self.storage


class SystemJudgeOut(BaseModel):
    """判题集群与提交队列概览。"""

    nodes_online: int
    capacity: int
    running_tasks: int
    free_slots: int
    pending: int
    judging: int
    oldest_pending_seconds: int | None = None



class SystemRequestsOut(BaseModel):
    """全站请求滑动窗口（分进程时汇总各 API Worker）。"""

    window_seconds: int
    total: int
    server_errors: int
    avg_ms: float | None = None
    p95_ms: int | None = None
    p99_ms: int | None = None


class SystemMetaOut(BaseModel):
    """采样元信息：sampled_at 为空表示尚未完成首轮采样。"""

    sampled_at: str | None = None
    sampler_ok: bool
    environment: str
    app_version: str
    degraded_sources: list[str] = []


class SystemStatusOut(BaseModel):
    """服务器状态聚合快照（GET /admin/system/status）。"""

    server: SystemServerOut
    process: SystemProcessOut
    services: SystemServicesOut
    judge: SystemJudgeOut
    requests: SystemRequestsOut
    meta: SystemMetaOut


class SiteBanner(BaseModel):
    """首页轮播海报项（site.banners 配置项元素；image 必填，title / link 可选）。"""

    image: str
    title: str = ""
    link: str = ""


class SitePublicConfig(BaseModel):
    """公开站点配置（GET /site-config）。"""

    name: str
    logo: str
    icp: str
    default_theme: str
    register_enabled: bool
    email_verify_enabled: bool
    banners: list[SiteBanner] = []
    announcement: str = ""


class EmailCodePolicy(BaseModel):
    """邮箱验证码安全策略。"""

    expire_seconds: int
    resend_seconds: int
    max_attempts: int


class SMTPConfig(BaseModel):
    """SMTP 发信配置。

    smtp_mode:
      - "ssl": 隐式 TLS（SMTP_SSL，常见端口 465）
      - "starttls": 明文连接后 STARTTLS 升级（常见端口 587）
      - "plain": 明文连接，不加密（仅内网可信场景）
    """

    host: str
    port: int
    username: str
    password: str
    sender: str
    smtp_mode: Literal["ssl", "starttls", "plain"]
