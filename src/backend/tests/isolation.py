"""Select disposable services before importing the application."""
from urllib.parse import urlsplit

from redis.asyncio.connection import parse_url
from sqlalchemy.engine import make_url


def configure_test_services(env):
    db = env.get("TEST_DATABASE_URL", "postgresql+asyncpg://pigeonoj:pigeonoj@localhost:5432/pigeonoj_test")
    redis = env.get("TEST_REDIS_URL", "redis://localhost:6379/15")
    name = make_url(db).database
    if not name or not name.endswith("_test") or make_url(db).query:
        raise ValueError("TEST_DATABASE_URL must use a dedicated *_test database without query parameters")
    if env.get("DATABASE_URL") and make_url(env["DATABASE_URL"]).database == name:
        raise ValueError("TEST_DATABASE_URL overlaps DATABASE_URL")
    if urlsplit(redis).query or parse_url(redis).get("db") != 15:
        raise ValueError("TEST_REDIS_URL must use dedicated DB 15 without query parameters")
    if env.get("REDIS_URL") and parse_url(env["REDIS_URL"]).get("db") == 15:
        raise ValueError("Reserve Redis DB 15 for tests")
    return dict(DATABASE_URL=db, TEST_DATABASE_URL=db, REDIS_URL=redis, TEST_REDIS_URL=redis)
