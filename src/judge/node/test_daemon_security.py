"""判题节点侧输入与传输校验（P2-7 / P2-11 回归）。"""
from __future__ import annotations

import asyncio
import itertools

import pytest

from config import JudgeNodeConfig
from daemon import (
    NodeDaemon,
    _gateway_host,
    _is_public_host,
    _normalize_case_id,
    _to_result_message,
    _validate_job_identity,
    _validate_plaintext_transport,
)
from executor import JudgeWorkerError
from gen import judge_pb2

_UUID = "123e4567-e89b-12d3-a456-426614174000"


def test_validate_job_identity_accepts_uuid_and_fingerprint():
    _validate_job_identity(_UUID, "a" * 32)
    _validate_job_identity(_UUID, "")


@pytest.mark.parametrize(
    "problem_id,version",
    [
        ("../evil", "a" * 32),
        ("p1", "a" * 32),
        (_UUID, "../evil"),
        (_UUID, "not-a-fingerprint"),
    ],
)
def test_validate_job_identity_rejects_bad_fields(problem_id, version):
    with pytest.raises(JudgeWorkerError):
        _validate_job_identity(problem_id, version)


def test_normalize_case_id_rejects_path_components():
    assert str(_normalize_case_id(_UUID)) == _UUID
    with pytest.raises(JudgeWorkerError):
        _normalize_case_id("1/../../etc/passwd")


def test_gateway_host_parses_supported_forms():
    assert _gateway_host("127.0.0.1:50051") == "127.0.0.1"
    assert _gateway_host("https://example.com:443") == "example.com"
    assert _gateway_host("[::1]:50051") == "::1"


def test_is_public_host():
    assert not _is_public_host("127.0.0.1")
    assert not _is_public_host("10.0.0.1")
    assert _is_public_host("8.8.8.8")


def test_plaintext_public_gateway_rejected():
    cfg = JudgeNodeConfig()
    cfg.server.address = "8.8.8.8:50051"
    cfg.server.tls = False
    with pytest.raises(SystemExit):
        _validate_plaintext_transport(cfg)


def test_plaintext_private_gateway_allowed():
    cfg = JudgeNodeConfig()
    cfg.server.address = "10.0.0.1:50051"
    cfg.server.tls = False
    _validate_plaintext_transport(cfg)


def test_tls_public_gateway_allowed():
    cfg = JudgeNodeConfig()
    cfg.server.address = "example.com:443"
    cfg.server.tls = True
    _validate_plaintext_transport(cfg)

def test_result_message_carries_dispatch_token():
    """回归（派发令牌）：节点回传的 JudgeResult 必须原样携带 dispatch_token。"""
    msg = _to_result_message({
        "submission_id": "s",
        "status": "accepted",
        "dispatch_token": "tok",
        "cases": [],
    })
    assert msg.result.dispatch_token == "tok"

def test_outbox_prioritizes_heartbeat_over_result():
    """上行队列心跳优先：后端落库慢时判活消息不被结果消息阻塞。"""
    daemon = object.__new__(NodeDaemon)
    daemon.outbox = asyncio.PriorityQueue()
    daemon._outbox_seq = itertools.count()

    daemon._put_outbox(
        judge_pb2.NodeMessage(result=judge_pb2.JudgeResult(submission_id="s")),
        priority=1,
    )
    daemon._put_outbox(judge_pb2.NodeMessage(heartbeat=judge_pb2.Heartbeat()), priority=0)

    first = daemon.outbox.get_nowait()
    second = daemon.outbox.get_nowait()
    assert first[2].WhichOneof("payload") == "heartbeat"
    assert second[2].WhichOneof("payload") == "result"