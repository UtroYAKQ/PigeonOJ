"""SQLite cases / staging / dispatch. Real SQL runs only in node integration tests."""
import hashlib
import uuid

import pytest
import pytest_asyncio

from app.core.database import SessionLocal
from app.models.judge import SandboxConfig, Submission
from app.rpc import judge_gateway as gateway, judge_jobs as jobs
from app.rpc.gen import judge_pb2
from .test_problems import _create_problem, _get_cases

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture()
async def problem(client, admin_headers, fake_storage):
    async with SessionLocal() as db:
        db.add(SandboxConfig(language="sqlite"))
        await db.commit()
    item = await _create_problem(client, admin_headers)
    path = "/api/v1/problems/" + item["id"]
    assert (await client.put(path, headers=admin_headers, json={"allowed_languages": "sql"})).json()["code"] == 0
    return path


async def test_language_scope_and_ratios(problem, client, admin_headers, user_headers):
    assert (await client.get(problem, headers=admin_headers)).json()["data"]["allowed_languages"] == "sql"
    resp = await client.post(problem + "/run-code", headers=admin_headers, json={"language": "cpp17", "code": "1"})
    assert resp.json()["code"] == 1001
    assert (await client.put(problem, headers=admin_headers, json={"allowed_languages": []})).json()["code"]
    scope = ["cpp17", "java21"]
    await client.put(problem, headers=admin_headers, json={"allowed_languages": scope})
    assert (await client.get(problem, headers=admin_headers)).json()["data"]["allowed_languages"] == scope
    url = "/api/v1/admin/configs/language-ratios"
    assert (await client.get(url, headers=user_headers)).json()["code"]
    item = {"language": "sqlite", "time_ratio": 1.75, "memory_ratio": 2}
    assert item in (await client.put(url, headers=admin_headers, json={"items": [item]})).json()["data"]
    assert item in (await client.get(url, headers=admin_headers)).json()["data"]
    item["time_ratio"] = 0
    assert (await client.put(url, headers=admin_headers, json={"items": [item]})).json()["code"]


async def test_optional_outputs_and_public_samples(problem, client, admin_headers, user_headers):
    path = problem + "/test-cases"
    resp = await client.put(path, headers=admin_headers, json={"cases": [
        {"input": ""}, {"input": "", "expected_output": ""},
    ]})
    assert resp.json()["code"] == 0
    first, second = (await client.get(path, headers=admin_headers)).json()["data"]["cases"]
    assert first["expected_output"] is None and second["expected_output"] == ""
    resp = await client.patch(path, headers=admin_headers, json={"upserts": [
        {"id": first["id"], "expected_output": ""}, {"id": second["id"], "has_output": False},
    ]})
    new = resp.json()["data"]["cases"]
    assert [c["expected_output"] for c in new] == ["", None]
    assert all(c["id"] != old["id"] for c, old in zip(new, [first, second], strict=True))
    resp = await client.patch(path, headers=admin_headers, json={"upserts": [
        {"id": new[0]["id"], "name": "renamed"},
    ]})
    assert resp.json()["data"]["cases"][0]["expected_output"] == ""
    resp = await client.patch(path, headers=admin_headers, json={"upserts": [{"has_output": False}]})
    assert resp.json()["code"] == 1001
    assert (await client.get(path, headers=user_headers)).json()["code"] != 0
    resp = await client.put(problem + "/samples", headers=admin_headers, json={
        "samples": [{"input": ""}, {"input": "", "output": ""}],
    })
    assert resp.json()["code"] == 0
    detail = (await client.get(problem, headers=admin_headers)).json()["data"]
    assert not detail["has_sqlite_standard"]
    assert [s["output"] for s in detail["samples"]] == [None, ""]
    assert not {"cases", "sqlite_standards", "pending_sqlite_standards"}.intersection(detail)


async def reference_job(client, headers, problem):
    path = problem + "/test-cases"
    resp = await client.patch(path, headers=headers, json={
        "upserts": [{"input": ""}],
    })
    assert resp.json()["code"] == 0
    await client.post(problem + "/verify", headers=headers, json={})
    resp = await client.post(problem + "/verify", headers=headers, json={"language": "sqlite", "code": "SELECT 1"})
    sid = uuid.UUID(resp.json()["data"]["submission_id"])
    async with SessionLocal() as db:
        job = await jobs.build_job_bundle(db, sid)
        assert job.sqlite_reference
        files = [p async for p, _ in jobs.stream_problem_data(db, uuid.UUID(job.problem_id), job.data_version)]
        assert files == ["manifest.json", f"cases/{job.cases[0].test_case_id}.in"]
        return job


def outcome(job, data):
    return gateway._to_outcome(judge_pb2.JudgeResult(
        submission_id=job.submission_id, status="accepted", dispatch_token=job.dispatch_token,
        error_message="sensitive", cases=[judge_pb2.CaseResult(
            test_case_id=job.cases[0].test_case_id, status="accepted",
            sqlite_standard=data, message=b"sensitive",
        )],
    ))


# Protocol fixture for a logical empty database.
EMPTY = b"PSDB2\x00" + hashlib.sha256(b"").digest() + bytes(32) + b"PSQ1\x00\x00\x00\x02[]"


async def test_standards_only_promoted_on_apply(problem, client, admin_headers, user_headers, fake_storage, monkeypatch):
    job = await reference_job(client, admin_headers, problem)
    async with SessionLocal() as db:
        assert await jobs.apply_job_result(db, outcome(job, EMPTY), storage=fake_storage)
        assert not await jobs.apply_job_result(db, outcome(job, EMPTY), storage=fake_storage)
        plan = await jobs.build_problem_data_plan(db, uuid.UUID(job.problem_id))
        assert plan.case_count == 0
    detail = await client.get("/api/v1/submissions/" + job.submission_id, headers=admin_headers)
    assert "sensitive" not in detail.text and "PSDB2" not in detail.text
    assert (await client.post(problem + "/test-cases/apply", headers=admin_headers)).json()["code"] == 0
    assert (await client.post(problem + "/publish", headers=admin_headers)).json()["code"] == 0
    await client.patch(problem + "/test-cases", headers=admin_headers, json={
        "upserts": [{"input": "hidden"}],
    })
    await client.put(problem + "/samples", headers=admin_headers, json={"samples": [{"input": "public"}]})
    body = {"problem_id": job.problem_id, "code": "SELECT 2", "language": "sqlite"}
    resp = await client.post("/api/v1/submissions", headers=user_headers, json=body)
    async with SessionLocal() as db:
        active = await jobs.build_job_bundle(db, uuid.UUID(resp.json()["data"]["submission_id"]))
        assert not active.sqlite_reference and len(active.cases) == 1
        assert active.data_version != job.data_version
        assert active.cases[0].sqlite_standard_sha256 == hashlib.sha256(EMPTY).digest()
        files = {p: v async for p, v in jobs.stream_problem_data(db, uuid.UUID(job.problem_id), active.data_version)}
        assert files[f"cases/{job.cases[0].test_case_id}.dbref"] == EMPTY
        assert b"hidden" not in files.values()
    assert (await client.put(problem + "/spj", headers=admin_headers, json={"code": "x"})).json()["code"] == 1001
    resp = await client.post("/api/v1/submissions", headers=user_headers, json={**body, "language": "cpp17"})
    assert resp.json()["code"] == 1001

    async def run(**kwargs):
        return jobs.RunCodeOutcome("id", "ok", kwargs["stdin_data"], None, 1, 1)

    async def allow(*args):
        return True

    monkeypatch.setattr("app.services.judge.SelfTestService.try_claim_cooldown", allow)
    monkeypatch.setattr("app.services.judge.dispatch_run_code", run)
    for extra, expected in [({}, "public"), ({"input": ""}, ""), ({"input": "custom"}, "custom")]:
        resp = await client.post(problem + "/run-code", headers=user_headers, json={**body, **extra})
        assert resp.json()["data"]["output"] == expected

    await client.put(problem, headers=admin_headers, json={"allowed_languages": "default"})
    editing = (await client.get(problem, headers=admin_headers)).json()["data"]
    assert editing["pending_languages"] == "default" and editing["allowed_languages"] == "sql"
    public = (await client.get(problem, headers=user_headers)).json()["data"]
    assert public["pending_languages"] is None and public["allowed_languages"] == "sql"

    invitation = await client.post(
        problem + "/verify", headers=admin_headers, json={"invite_expires_hours": 1},
    )
    assert invitation.json()["code"] == 0, invitation.text
    token = invitation.json()["data"]["invite"]["token"]
    allowed = await client.post(
        problem + "/run-code", headers=user_headers,
        json={**body, "language": "cpp17", "invite_token": token},
    )
    assert allowed.json()["data"]["status"] == "ok"
    unchanged = await client.post(problem + "/run-code", headers=user_headers, json=body)
    assert unchanged.json()["data"]["output"] == "public"
    outside_scope = await client.post(
        problem + "/run-code", headers=user_headers, json={**body, "invite_token": token},
    )
    assert outside_scope.json()["code"] == 1001


@pytest.mark.parametrize("stale", [True, False])
async def test_invalid_or_late_reference_cannot_apply(problem, client, admin_headers, fake_storage, stale):
    job = await reference_job(client, admin_headers, problem)
    if stale:
        await client.patch(problem + "/test-cases", headers=admin_headers, json={"upserts": [{"id": job.cases[0].test_case_id, "input": "changed"}]})
        assert len(await _get_cases(client, admin_headers, job.problem_id)) == 1
    async with SessionLocal() as db:
        assert await jobs.apply_job_result(db, outcome(job, EMPTY if stale else b"bad"), storage=fake_storage)
        assert (await db.get(Submission, uuid.UUID(job.submission_id))).status == "system_error"
    assert (await client.post(problem + "/test-cases/apply", headers=admin_headers)).json()["code"] == 3002
