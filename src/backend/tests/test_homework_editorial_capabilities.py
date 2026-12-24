"""作业时间许可不能扩大团队借题的裸题题解权限。"""
from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.core.database import SessionLocal
from app.models.problem import Problem
from app.models.team import Homework

from .test_team_endpoints import _seed_org_problem
from .test_team_problem_set_board import (
    _approve_all, _create_team, _org_admin_headers, _seed_problem, _user_headers,
)


async def test_homework_editorial_requires_direct_problem_access(client):
    email = "editorial-hw@pigeonoj.dev"
    owner, org = await _org_admin_headers(client, email, "作业题解教练")
    team = await _create_team(client, owner, org, "作业题解队")
    member = await _user_headers(client, "editorial-student@pigeonoj.dev", "学生")
    team_root = f"/api/v1/teams/{team}"
    await client.post(team_root + "/applications", json={}, headers=member)
    await _approve_all(client, team, owner)
    public_pid = await _seed_problem("公开题")
    private_pid = await _seed_problem("引用后私有题")
    org_pid = await _seed_org_problem("组织题", org_id=org, owner_email=email)
    for pid in (private_pid, org_pid):
        reference = await client.post(team_root + "/problems/references", headers=owner, json={"problem_id": pid})
        assert reference.json()["code"] == 0, reference.text

    now = datetime.now(timezone.utc)
    response = await client.post(team_root + "/homeworks", headers=owner, json={
        "title": "作业题解权限", "problem_ids": [public_pid, private_pid, org_pid],
        "starts_at": (now - timedelta(hours=1)).isoformat(),
        "due_at": (now + timedelta(hours=1)).isoformat(),
        "show_editorial": False,
    })
    assert response.json()["code"] == 0, response.text
    hw_id = response.json()["data"]["id"]
    root = team_root + f"/homeworks/{hw_id}/problems"

    async def homework_flag(pid, headers):
        response = await client.get(f"{root}/{pid}", headers=headers)
        assert response.status_code == 200, response.text
        return response.json()["data"]["can_view_editorial"]

    async with SessionLocal() as db:
        private = await db.get(Problem, UUID(private_pid))
        private.visibility = "private"
        await db.commit()

    # 即使管理者不受作业时间开关限制，只有真实裸题权才可打开题解。
    assert await homework_flag(public_pid, owner)
    assert not await homework_flag(private_pid, owner)
    assert await homework_flag(org_pid, owner)
    for pid in (public_pid, private_pid, org_pid):
        assert not await homework_flag(pid, member)

    # 允许作业进行中读题解，但不把团队引用授权扩展到题目题解。
    async with SessionLocal() as db:
        task = await db.get(Homework, UUID(hw_id))
        task.show_editorial = True
        await db.commit()
    assert await homework_flag(public_pid, member)
    for pid in (private_pid, org_pid):
        assert not await homework_flag(pid, member)
        response = await client.get(f"/api/v1/problems/{pid}/editorial", headers=member)
        assert response.status_code == 403, response.text

    # 截止后仍然维持裸题权限判断。
    async with SessionLocal() as db:
        task = await db.get(Homework, UUID(hw_id))
        task.show_editorial = False
        task.starts_at = now - timedelta(hours=3)
        task.due_at = now - timedelta(hours=2)
        await db.commit()
    assert await homework_flag(public_pid, member)
    assert not await homework_flag(private_pid, member)
    assert not await homework_flag(org_pid, member)
    assert (await client.get(f"/api/v1/problems/{org_pid}/editorial", headers=owner)).status_code == 200
