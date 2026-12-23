import pytest

from .isolation import configure_test_services

pytestmark = pytest.mark.no_db


def test_ignore_application_redis():
    env = {"REDIS_URL": "redis://localhost/0"}
    env.update(configure_test_services(env))
    assert env["REDIS_URL"] == "redis://localhost:6379/15"


@pytest.mark.parametrize("env", [
    {"TEST_DATABASE_URL": "postgresql://localhost/live"},
    {"DATABASE_URL": "postgresql://localhost/pigeonoj_test"},
    {"TEST_REDIS_URL": "redis://localhost/0"},
    {"TEST_REDIS_URL": "redis://localhost/15?db=0"},
    {"REDIS_URL": "redis://localhost/15"},
])
def test_reject_unsafe_targets(env):
    with pytest.raises(ValueError):
        configure_test_services(env)
