"""全局配置：src/backend/backend.toml 为唯一配置文件，.env / 环境变量可覆盖。

优先级（高 → 低）：进程环境变量 > .env > backend.toml。
本类只做映射，不建立任何外部连接
（数据库 / Redis / S3 的连接在后端业务模块中按需初始化）。
"""
from functools import lru_cache
from pathlib import Path

import tomllib
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

# backend 目录：config.py 位于 src/backend/app/settings/ 下，向上两级即 src/backend（与 CWD 无关）
_BACKEND_ROOT = Path(__file__).resolve().parents[2]
# 仓库根目录：.env 约定位置（docs/operations.md）
_REPO_ROOT = _BACKEND_ROOT.parent.parent


class FlatTomlSource(TomlConfigSettingsSource):
    """读取 backend.toml 并把 [section] key 拍平为扁平字段名。

    规则：section_key 是字段则加前缀（[s3] endpoint → s3_endpoint），
    否则用裸键名（[app] environment → environment）。
    """

    def __init__(self, settings_cls: type[BaseSettings], **kwargs) -> None:
        # 父类在 super().__init__ 之前就读文件，字段集合需先行取出
        self._field_names = frozenset(settings_cls.model_fields)
        super().__init__(settings_cls, **kwargs)

    def _read_file(self, file_path: Path) -> dict:
        with open(file_path, "rb") as fh:
            data = tomllib.load(fh)
        # 旧配置必须先映射整个段，避免 secret_key 被拍平成应用主密钥。
        if "minio" in data:
            data["s3"] = {**data.pop("minio"), **data.get("s3", {})}
        flat: dict = {}
        for section, value in data.items():
            if isinstance(value, dict):
                for key, item in value.items():
                    flat[f"{section}_{key}" if f"{section}_{key}" in self._field_names else key] = item
            else:
                flat[section] = value
        return flat


class Settings(BaseSettings):
    # ---- 运行环境 ----
    environment: str  # development / production
    secret_key: str  # 生产环境必改
    log_level: str

    # ---- HTTP 服务（本地开发 run.py；生产容器 CMD 固定 8000）----
    server_port: int = 8000
    backend_role: Literal["all", "api", "gateway", "scheduler"] = "all"
    judge_internal_target: str = ""
    judge_internal_bind: str = "127.0.0.1:50052"
    judge_internal_token: str = ""

    @model_validator(mode="after")
    def _validate_internal_rpc(self) -> "Settings":
        if self.backend_role != "all":
            token = self.judge_internal_token
            if len(token) < 32 or not token.isascii() or not token.isprintable() or token.strip() != token:
                raise ValueError("分进程部署需设置至少 32 位可打印 ASCII 的 JUDGE_INTERNAL_TOKEN")
            if token in self.gateway_tokens or token == self.secret_key:
                raise ValueError("JUDGE_INTERNAL_TOKEN 不得复用主密钥或节点令牌")
            if self.backend_role != "gateway" and not self.judge_internal_target:
                raise ValueError("分进程客户端需设置 JUDGE_INTERNAL_TARGET")
        return self

    # ---- PostgreSQL ----
    database_url: str
    # 连接池：常驻池 + 突发溢出上限（默认按百人并发判题轮询留量；生产可按 env 覆盖，
    # 需与 PostgreSQL max_connections 及后端副本数匹配）
    db_pool_size: int = 20
    db_max_overflow: int = 30

    # ---- Redis ----
    redis_url: str

    # Trusted public web origins that serve this installation's /api/v1/files/.
    # Explicit, never inferred from request Host, CORS or user-provided Markdown.
    storage_public_origins: list[str] = Field(default_factory=list)

    @field_validator("storage_public_origins")
    @classmethod
    def _validate_public_origins(cls, values: list[str]) -> list[str]:
        normalized: set[str] = set()
        for value in values:
            parts = urlsplit(value)
            if (parts.scheme not in {"http", "https"} or not parts.hostname
                    or parts.username is not None or parts.password is not None
                    or parts.path not in {"", "/"} or parts.query or parts.fragment
                    or any(c.isspace() for c in value)):
                raise ValueError("STORAGE_PUBLIC_ORIGINS 只接受完整站点源，不含路径或凭证")
            normalized.add(f"{parts.scheme}://{parts.netloc.lower()}")
        return sorted(normalized)

    # ---- S3 ----
    s3_endpoint: str = Field(validation_alias=AliasChoices("s3_endpoint", "minio_endpoint"))
    s3_access_key: str = Field(validation_alias=AliasChoices("s3_access_key", "minio_access_key"))
    s3_secret_key: str = Field(validation_alias=AliasChoices("s3_secret_key", "minio_secret_key"))
    s3_bucket: str = Field(validation_alias=AliasChoices("s3_bucket", "minio_bucket"))
    s3_secure: bool = Field(validation_alias=AliasChoices("s3_secure", "minio_secure"))

    s3_provider: Literal["rustfs", "minio", "external"] | None = None
    s3_region: str = "us-east-1"
    s3_addressing_style: Literal["path", "virtual", "auto"] = "path"
    s3_auto_create_bucket: bool = True

    @property
    def s3_url(self) -> str:
        scheme = "https" if self.s3_secure else "http"
        return f"{scheme}://{self.s3_endpoint}"

    @property
    def s3_address(self) -> tuple[str, int]:
        parsed = urlsplit(self.s3_url)
        return parsed.hostname or "", parsed.port or (443 if self.s3_secure else 80)

    @field_validator("s3_endpoint")
    @classmethod
    def _validate_s3_endpoint(cls, value: str) -> str:
        parsed = urlsplit(f"//{value}")
        if (
            not parsed.hostname or parsed.username is not None or parsed.port == 0
            or any(c.isspace() or c in "/?#@\\" for c in value) or value.endswith(":")
        ):
            raise ValueError("S3_ENDPOINT 请填写主机名和可选端口，协议由 S3_SECURE 指定")
        return value

    @field_validator("s3_bucket", "s3_region", "s3_access_key", "s3_secret_key")
    @classmethod
    def _nonempty_s3_setting(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("S3 配置不能为空")
        return value

    # ---- 判题节点网关（docs/contracts.md §10.10）----
    # 注册令牌（逗号分隔多个）；为空则网关不启动。判题节点凭其一完成注册。
    judge_gateway_tokens: str
    judge_grpc_host: str
    judge_grpc_port: int
    judge_heartbeat_interval_seconds: int

    # ---- CORS ----
    cors_origins: list[str]

    @property
    def gateway_tokens(self) -> list[str]:
        return [item.strip() for item in self.judge_gateway_tokens.split(",") if item.strip()]

    @field_validator(
        "database_url", "redis_url", "s3_endpoint", mode="before"
    )
    @classmethod
    def _strip_url_whitespace(cls, v: object) -> object:
        """去除连接串首尾空白：cmd 中 `set VAR=...` 行尾误带空格会污染值（如 database "pigeonoj "）。"""
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _reject_weak_production_defaults(self) -> "Settings":
        """生产环境弱默认值 fail-fast（backend.toml 的开发占位不得直接上线）。"""
        if self.environment != "production":
            return self
        if len(self.secret_key) < 32 or self.secret_key == "change-me-to-a-random-string":
            raise ValueError("生产环境 secret_key 必须为至少 32 位随机字符串")
        if "*" in self.cors_origins:
            raise ValueError("生产环境 cors_origins 不能为 *")
        if self.s3_access_key in {"pigeonoj", "rustfsadmin", "minioadmin"} or self.s3_secret_key in {
            "pigeonoj-minio-secret", "rustfsadmin", "minioadmin"
        }:
            raise ValueError("生产环境 S3 凭证必须覆盖默认值")
        return self

    model_config = SettingsConfigDict(
        # .env 候选路径：文档约定为仓库根目录；../ 与 ./ 兼容历史 CWD 约定
        env_file=("../.env", ".env", _REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        hide_input_in_errors=True,
        extra="ignore",  # 忽略未声明的变量（如 VITE_API_BASE_URL、模型 Key、POSTGRES_USER）
        # TOML 候选路径（_read_files 逐个尝试，存在即加载）：
        # 本地开发 cwd=src/backend 或容器 WORKDIR=/app → ./；任意 CWD 兜底 → 按源码定位 backend 目录
        toml_file=("backend.toml", _BACKEND_ROOT / "backend.toml"),
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # 元组顺序即优先级：靠前覆盖靠后
        return (init_settings, env_settings, dotenv_settings, FlatTomlSource(settings_cls), file_secret_settings)


@lru_cache
def get_settings() -> Settings:
    return Settings()
