"""Run from the repository root using Docker Compose v2."""
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def services(node=False, *, env_file=".env.example", **values):
    args = ["docker", "compose", "--env-file"]
    if node:
        args += [".env.node.example", "--project-directory", ".", "-f", "docker/docker-compose-node.yml"]
    else:
        args += [env_file, "-f", "docker/docker-compose.yml"]
    environ = {k: v for k, v in os.environ.items() if not k.startswith(("S3_", "MINIO_"))}
    result = subprocess.check_output(
        args + ["config", "--no-env-resolution", "--format", "json"], env={**environ, **values}
    )
    return json.loads(result)["services"]


for port in ("0", "18080", "19200"):
    node = services(True, JUDGE_ADMIN_PORT=port, JUDGE_NODE_MEM_LIMIT="")["judge-node"]
    assert Path(node["build"]["context"]).resolve() == Path("src/judge").resolve()
    assert node["environment"]["JUDGE_ADMIN_PUBLISH_PORT"] == port
    mapping, = node["ports"]
    assert mapping["host_ip"] == "127.0.0.1" and mapping["target"] == 18080
    if port != "0":
        assert mapping["published"] == port
    assert int(node["mem_limit"]) >= (2 * (4 + 1) * 512 + 1024) * 1024**2

for host, port in [("127.0.0.1", "50051"), ("192.0.2.1", "51051")]:
    gateway = services(S3_ACCESS_KEY="test-access", S3_SECRET_KEY="test-secret", JUDGE_GRPC_PORT=port, JUDGE_GRPC_PUBLISH_HOST=host)["gateway"]
    mapping, = gateway["ports"]
    assert mapping["host_ip"] == host
    assert mapping["target"] == int(port) and mapping["published"] == port

# 新部署、原地升级、外部端点三种情况下，四个角色必须使用同一个桶端点。

with TemporaryDirectory() as folder:
    legacy = Path(folder) / "old.env"
    legacy.write_text("MINIO_ENDPOINT=localhost:9000\nMINIO_ACCESS_KEY=old-access\n")
    old = services(env_file=str(legacy))
    new = services(S3_ACCESS_KEY="test-access", S3_SECRET_KEY="test-secret")
    external = services(S3_PROVIDER="external", S3_ENDPOINT="s3.example.org", S3_SECURE="true")
    assert "minio" in old and "rustfs" not in old
    assert old["minio"]["volumes"][0]["source"] == "miniodata"
    assert old["minio"]["environment"]["MINIO_ROOT_USER"] == "old-access"
    assert "rustfs" in new and "minio" not in new
    assert new["rustfs"]["volumes"][0]["source"] == "rustfsdata"
    assert not new["rustfs"].get("ports")
    assert new["rustfs"]["environment"]["RUSTFS_ACCESS_KEY"] == "test-access"
    assert "minio" not in external and "rustfs" not in external
    for config, endpoint in ((old, "minio:9000"), (new, "rustfs:9000"), (external, "s3.example.org")):
        for name in ("backend", "migrate", "gateway", "scheduler"):
            assert config[name]["environment"]["S3_ENDPOINT"] == endpoint


# Installer uses the original platform and judge services on one isolated network.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.install_single import PROJECT, build_env, env_text, safe_env  # noqa: E402

with TemporaryDirectory() as folder:
    config = Path(folder) / ".env"
    for origin, port, host in (("http://192.0.2.10:8080", 8080, "0.0.0.0"), ("https://oj.example.org", 18080, "127.0.0.1")):
        values = build_env(origin, port, host)
        config.write_text(env_text(values), encoding="utf-8")
        result = subprocess.check_output([
            "docker", "compose", "--env-file", str(config), "-p", PROJECT,
            "-f", "docker/docker-compose.yml", "-f", "docker/docker-compose-single.yml",
            "config", "--no-env-resolution", "--format", "json",
        ], env=safe_env())
        single = json.loads(result)["services"]
        assert set(single) == {"db", "redis", "rustfs", "migrate", "backend", "gateway", "scheduler", "frontend", "judge-node"}
        assert all(not service.get("ports") for name, service in single.items() if name != "frontend")
        mapping, = single["frontend"]["ports"]
        assert mapping["target"] == 80 and mapping["published"] == str(port) and mapping["host_ip"] == host
        node = single["judge-node"]
        assert Path(node["build"]["context"]).resolve() == Path("src/judge").resolve()
        assert node["privileged"] and node["cgroup"] == "host"
        assert node["environment"]["SERVER_ADDRESS"] == "gateway:50051"
        assert node["environment"]["SERVER_TOKEN"] == values["JUDGE_GATEWAY_TOKENS"]
        assert node["environment"]["JUDGE_ADMIN_PUBLISH_PORT"] == "0"
        assert node["networks"] == single["gateway"]["networks"]
        assert {v["source"] for v in node["volumes"]} == {"nodeworkspace", "nodecache"}
        assert single["migrate"]["depends_on"]["rustfs"]["condition"] == "service_healthy"
        assert all(single[n]["image"] == "pigeonoj/backend:single-local" for n in ("migrate", "backend", "gateway", "scheduler"))
