"""Run from the repository root using Docker Compose v2."""
import json
import os
import subprocess
from pathlib import Path


def services(node=False, **values):
    args = ["docker", "compose", "--env-file"]
    if node:
        args += [".env.node.example", "--project-directory", ".", "-f", "docker/docker-compose-node.yml"]
    else:
        args += [".env.example", "-f", "docker/docker-compose.yml"]
    result = subprocess.check_output(
        args + ["config", "--no-env-resolution", "--format", "json"], env={**os.environ, **values}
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
    gateway = services(JUDGE_GRPC_PORT=port, JUDGE_GRPC_PUBLISH_HOST=host)["gateway"]
    mapping, = gateway["ports"]
    assert mapping["host_ip"] == host
    assert mapping["target"] == int(port) and mapping["published"] == port
