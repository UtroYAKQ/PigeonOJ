"""S3 配置、兼容优先级和生产防护。"""
import pytest
from pydantic import ValidationError

from app.settings.config import Settings

pytestmark = pytest.mark.no_db


def test_s3_alias_precedence(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("S3_ENDPOINT=dotenv:1234\nMINIO_BUCKET=legacy\nMINIO_SECURE=true\n")
    for key in ("S3_BUCKET", "MINIO_BUCKET", "MINIO_SECURE", "S3_SECURE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("MINIO_ENDPOINT", "legacy:9000")
    monkeypatch.delenv("S3_ENDPOINT", raising=False)
    settings = Settings(_env_file=env)
    assert settings.s3_url == "https://legacy:9000"
    assert settings.s3_bucket == "legacy"
    monkeypatch.setenv("S3_ENDPOINT", "[::1]")
    assert Settings(_env_file=env).s3_address == ("::1", 443)


@pytest.mark.parametrize("endpoint", ["", "http://host", "host/path", "a@host", "host:0", "host:99999"])
def test_invalid_s3_endpoint(endpoint):
    with pytest.raises(ValidationError):
        Settings(s3_endpoint=endpoint)


def test_production_legacy_credentials(monkeypatch):
    monkeypatch.setenv("MINIO_ACCESS_KEY", "pigeonoj")
    monkeypatch.delenv("S3_ACCESS_KEY", raising=False)
    with pytest.raises(ValidationError, match="S3"):
        Settings(_env_file=None, environment="production", secret_key="x" * 40, cors_origins=[])
