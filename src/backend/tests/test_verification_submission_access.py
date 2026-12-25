"""验题提交的专用归属、权限顺序与统一频控。"""
from uuid import UUID

import pytest
from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.core.exceptions import APIError, RATE_LIMITED, RATE_SEND_TOO_FREQUENT, RESOURCE_STATE_CONFLICT
from app.models.judge import Submission
from app.models.problem import Problem
from app.services import judge
from app.services.system_config import ConfigService

from .test_contests import _seed_problem
from .test_judge_dispatch import _seed_problem_with_case


async def _invite(client, admin_headers, pid):
    path = f"/api/v1/problems/{pid}/verify"
    result = await client.post(path, headers=admin_headers, json={"invite_expires_hours": 24})
    assert result.status_code == 200, result.text
    data = result.json()["data"]
    return path, data["invite"]["token"], UUID(data["verification_id"])


@pytest.mark.parametrize("published", [False, True], ids=["private-draft", "public-published"])
async def test_invite_submission_uses_verification_context(
    client, admin_headers, user_headers, fake_storage, published,
):
    pid = (
        await _seed_problem_with_case(fake_storage)
        if published else await _seed_problem("私有草稿待验", status="draft", visibility="private")
    )
    path, token, verification_id = await _invite(client, admin_headers, pid)
    result = await client.post(path, headers=user_headers, json={
        "language": "cpp17", "code": "int main(){}", "invite_token": token,
    })
    assert result.status_code == 200, result.text
    sid = UUID(result.json()["data"]["submission_id"])
    async with SessionLocal() as db:
        row = await db.get(Submission, sid)
        assert row.submit_type == "verify" and row.verification_id == verification_id
        assert row.problem_title_snapshot == (await db.get(Problem, UUID(pid))).title
    own = await client.get(path + "/submissions", headers=user_headers, params={"invite_token": token})
    assert own.status_code == 200
    assert [row["id"] for row in own.json()["data"]["items"]] == [str(sid)]
    learning = await client.get("/api/v1/submissions", headers=user_headers, params={"problem_id": pid})
    assert learning.status_code == 200
    assert learning.json()["data"]["total"] == 0


async def test_pending_verification_not_disclosed_without_authority(client, admin_headers, user_headers):
    pid = await _seed_problem("待验状态隔离", status="draft", visibility="private")
    path = f"/api/v1/problems/{pid}/verify"
    payload = {"language": "cpp17", "code": "int main(){}"}
    before = await client.post(path, headers=user_headers, json=payload)
    assert before.status_code == 403, before.text
    owner = await client.post(path, headers=admin_headers, json=payload)
    assert owner.status_code == 404, owner.text
    await _invite(client, admin_headers, pid)
    after = await client.post(path, headers=user_headers, json=payload)
    assert after.status_code == 403
    assert after.json()["code"] == before.json()["code"]
    assert after.json()["message"] == before.json()["message"]


async def test_verify_respects_capacity_cooldown_and_releases_failed_slot(
    client, admin_headers, user_headers, monkeypatch,
):
    pid = await _seed_problem("验题频控", status="draft", visibility="private")
    path, token, _ = await _invite(client, admin_headers, pid)
    payload = {"language": "cpp17", "code": "int main(){}", "invite_token": token}
    original_config = ConfigService.get_category_configs

    async def get_category_configs(self, category, **kwargs):
        values = await original_config(self, category, **kwargs)
        if category == "sandbox":
            values = {**values, "sandbox.cooldown_seconds": 60}
            if validate := kwargs.get("validate"):
                validate(values)
        return values

    capacity_available = False

    async def has_capacity(self, max_concurrent):
        return capacity_available

    monkeypatch.setattr(ConfigService, "get_category_configs", get_category_configs)
    monkeypatch.setattr(judge.GatewaySubmissionDispatcher, "has_capacity", has_capacity)
    blocked = await client.post(path, headers=user_headers, json=payload)
    assert blocked.status_code == 429 and blocked.json()["code"] == RATE_LIMITED

    capacity_available = True
    original_attach = judge.attach_verification_code

    async def fail_attach(*args, **kwargs):
        raise APIError(RESOURCE_STATE_CONFLICT, "模拟创建失败", 409)

    monkeypatch.setattr(judge, "attach_verification_code", fail_attach)
    failed = await client.post(path, headers=user_headers, json=payload)
    assert failed.status_code == 409, failed.text
    monkeypatch.setattr(judge, "attach_verification_code", original_attach)
    good = await client.post(path, headers=user_headers, json=payload)
    assert good.status_code == 200, good.text
    cooldown = await client.post(path, headers=user_headers, json=payload)
    assert cooldown.status_code == 429 and cooldown.json()["code"] == RATE_SEND_TOO_FREQUENT
    async with SessionLocal() as db:
        count = await db.scalar(select(func.count()).select_from(Submission).where(Submission.problem_id == UUID(pid)))
        assert count == 1
