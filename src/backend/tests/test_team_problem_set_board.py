"""团队题单排行榜与提交记录集成测试（docs/contracts.md §8 / §6.5）。

覆盖：排行榜成员可见（题单内题目完成度聚合）、提交记录仅团队管理者可见、
练习口径（排除比赛 / 验题）、提交详情归属校验、非成员隔离。
"""
from __future__ import annotations

import uuid as uuid_mod
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.contest import Contest, ContestProblem, ContestRegistration
from app.models.judge import Submission
from app.models.problem import Problem, ProblemVerification
from app.models.user import User

from .conftest import api_login, create_org, register_user


async def _org_admin_headers(
    client: httpx.AsyncClient, email: str, nickname: str
) -> tuple[dict[str, str], str]:
    """注册用户 → 创建组织并任命其为组织管理员 → (headers, org_id)。"""
    await register_user(client, email, nickname=nickname)
    token = await api_login(client, email, "Pass@123")
    headers = {"Authorization": f"Bearer {token}"}
    uid = (await client.get("/api/v1/users/me", headers=headers)).json()["data"]["id"]
    org_id = await create_org(client, f"组织-{email}", [uid])
    return headers, org_id


async def _user_headers(client: httpx.AsyncClient, email: str, nickname: str) -> dict[str, str]:
    await register_user(client, email, nickname=nickname)
    token = await api_login(client, email, "Pass@123")
    return {"Authorization": f"Bearer {token}"}


async def _create_team(
    client: httpx.AsyncClient, headers: dict[str, str], org_id: str, name: str
) -> str:
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/teams",
        json={"name": name, "visibility": "public"},
        headers=headers,
    )
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]["id"]


async def _approve_all(client: httpx.AsyncClient, team_id: str, owner_headers: dict[str, str]) -> None:
    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=owner_headers)
    for application in resp.json()["data"]["items"]:
        resp = await client.post(
            f"/api/v1/teams/{team_id}/applications/{application['id']}/review",
            json={"approve": True},
            headers=owner_headers,
        )
        assert resp.json()["code"] == 0, resp.text


async def _seed_problem(title: str) -> str:
    async with SessionLocal() as db:
        admin = (
            await db.execute(select(User).where(User.email == "admin@pigeonoj.dev"))
        ).scalar_one()
        problem = Problem(
            title=title,
            background="B",
            description="D",
            input_description="I",
            output_description="O",
            owner_id=admin.id,
            status="published",
            visibility="public",
            verified_at=datetime.now(timezone.utc),
        )
        db.add(problem)
        await db.flush()
        problem_id = str(problem.id)
        await db.commit()
        return problem_id


async def _seed_verification(*, problem_id: str) -> str:
    async with SessionLocal() as db:
        verification = ProblemVerification(
            problem_id=uuid_mod.UUID(problem_id),
            status="pending",
        )
        db.add(verification)
        await db.flush()
        verification_id = str(verification.id)
        await db.commit()
        return verification_id


async def _seed_submission(
    *,
    email: str,
    problem_id: str,
    status: str,
    created_at: datetime | None = None,
    team_id: str | None = None,
    context_type: str | None = None,
    submit_type: str = "practice",
    contest_id: uuid_mod.UUID | None = None,
    verification_id: uuid_mod.UUID | None = None,
    score: int | None = None,
) -> str:
    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one()
        submission = Submission(
            user_id=user.id,
            problem_id=uuid_mod.UUID(problem_id),
            language="cpp17",
            code="int main() {}",
            status=status,
            submit_type=submit_type,
            context_type=context_type or ("team" if team_id else "global"),
            context_team_id=uuid_mod.UUID(team_id) if team_id else None,
            contest_id=contest_id,
            verification_id=verification_id,
            score=score if score is not None else (100 if status == "accepted" else 0),
            created_at=created_at or datetime.now(timezone.utc),
        )
        db.add(submission)
        await db.flush()
        submission_id = str(submission.id)
        await db.commit()
        return submission_id


async def test_team_set_board_and_submissions(
    client: httpx.AsyncClient,
) -> None:
    mentor, org_id = await _org_admin_headers(
        client, "boardmentor@pigeonoj.dev", "题单管理员"
    )
    team_id = await _create_team(client, mentor, org_id, "排行队")
    member = await _user_headers(client, "boardmember@pigeonoj.dev", "题单成员")
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=member)
    assert resp.json()["code"] == 0
    await _approve_all(client, team_id, mentor)

    p1 = await _seed_problem("题单一")
    p2 = await _seed_problem("题单二")
    p3 = await _seed_problem("题单外")

    set_id = (
        await client.post(
            f"/api/v1/teams/{team_id}/problem-sets",
            json={"title": "队内排行题单"},
            headers=mentor,
        )
    ).json()["data"]["id"]
    resp = await client.put(
        f"/api/v1/teams/{team_id}/problem-sets/{set_id}/items",
        json={"items": [{"problem_id": p1, "sort_order": 0}, {"problem_id": p2, "sort_order": 1}]},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text

    now = datetime.now(timezone.utc)
    # 管理员先 AC 第一题；成员随后 AC 第一题、并有一次 WA。
    await _seed_submission(
        team_id=team_id,
        email="boardmentor@pigeonoj.dev",
        problem_id=p1,
        status="accepted",
        created_at=now - timedelta(hours=2),
    )
    member_ac = await _seed_submission(
        team_id=team_id,
        email="boardmember@pigeonoj.dev",
        problem_id=p1,
        status="accepted",
        created_at=now - timedelta(hours=1),
    )
    await _seed_submission(
        team_id=team_id,
        email="boardmember@pigeonoj.dev",
        problem_id=p2,
        status="wrong_answer",
        created_at=now - timedelta(minutes=30),
    )
    # 比赛提交与题单外题目不进题单口径（排行榜 / 提交记录均排除）。
    # 使用真实比赛外键：直接插入随机 UUID 不再符合 submissions 的完整性约束。
    async with SessionLocal() as db:
        owner_id = await db.scalar(select(User.id).where(User.email == "boardmentor@pigeonoj.dev"))
        member_id = await db.scalar(select(User.id).where(User.email == "boardmember@pigeonoj.dev"))
        contest = Contest(
            title="题单统计隔离测试赛",
            owner_id=owner_id,
            contest_type="team",
            team_id=uuid_mod.UUID(team_id),
            rule_type="ACM",
            start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=1),
            register_start_time=now - timedelta(hours=2),
            register_end_time=now - timedelta(hours=1),
            status="running",
        )
        db.add(contest)
        await db.flush()
        contest_id = contest.id
        db.add_all([
            ContestProblem(contest_id=contest_id, problem_id=uuid_mod.UUID(p2), letter="A"),
            ContestRegistration(contest_id=contest_id, user_id=member_id),
        ])
        await db.commit()
    contest_submission = await _seed_submission(
        team_id=team_id,
        email="boardmember@pigeonoj.dev",
        problem_id=p2,
        status="accepted",
        submit_type="contest",
        contest_id=contest_id,
        created_at=now - timedelta(minutes=10),
    )
    # 验题提交同样排除（管理动作，不属于题单练习成绩）。
    verification_id = await _seed_verification(problem_id=p2)
    await _seed_submission(
        team_id=team_id,
        email="boardmember@pigeonoj.dev",
        problem_id=p2,
        status="accepted",
        submit_type="verify",
        verification_id=uuid_mod.UUID(verification_id),
        created_at=now - timedelta(minutes=5),
    )
    outside = await _seed_submission(
        team_id=team_id,
        email="boardmember@pigeonoj.dev",
        problem_id=p3,
        status="accepted",
        created_at=now,
    )

    other_team = await _create_team(client, mentor, org_id, "另一训练队")
    private_ids = [
        await _seed_submission(email="boardmember@pigeonoj.dev", problem_id=p2,
                               status="accepted", team_id=source)
        for source in (None, other_team)
    ]

    # ---- 排行榜：团队成员可见，按总分排行并逐题展示分数 ----
    board_url = f"/api/v1/teams/{team_id}/problem-sets/{set_id}/board"
    resp = await client.get(board_url, headers=member)
    body = resp.json()
    assert body["code"] == 0, resp.text
    board = body["data"]
    assert board["problem_count"] == 2
    assert board["total"] == 2
    assert board["page"] == 1
    assert [item["order"] for item in board["problems"]] == [1, 2]
    assert [row["rank"] for row in board["rows"]] == [1, 2]
    by_name = {row["nickname"]: row for row in board["rows"]}
    # 两人总分均为 100；成员第二题仅 WA → 0 分，比赛 AC 不计入
    assert by_name["题单管理员"]["total_score"] == 100
    assert by_name["题单管理员"]["scores"] == [100, None]
    assert by_name["题单成员"]["total_score"] == 100
    assert by_name["题单成员"]["scores"] == [100, 0]

    # 分页：page_size=1 只返回 1 行，rank 跨页连续
    resp = await client.get(f"{board_url}?page=2&page_size=1", headers=member)
    paged = resp.json()["data"]
    assert paged["total"] == 2
    assert paged["page"] == 2
    assert len(paged["rows"]) == 1
    assert paged["rows"][0]["rank"] == 2

    # 空题单：题目列为空，成员仍按总分 0 上榜
    empty_set_id = (
        await client.post(
            f"/api/v1/teams/{team_id}/problem-sets",
            json={"title": "空题单"},
            headers=mentor,
        )
    ).json()["data"]["id"]
    resp = await client.get(
        f"/api/v1/teams/{team_id}/problem-sets/{empty_set_id}/board", headers=member
    )
    empty_board = resp.json()["data"]
    assert empty_board["problem_count"] == 0
    assert empty_board["total"] == 2
    assert all(row["scores"] == [] for row in empty_board["rows"])

    # 非成员不可见
    outsider = await _user_headers(client, "boardoutsider@pigeonoj.dev", "外部用户")
    resp = await client.get(
        f"/api/v1/teams/{team_id}/problem-sets/{set_id}/board", headers=outsider
    )
    assert resp.json()["code"] == 2003

    # ---- 提交记录：仅团队管理者可见 ----
    url = f"/api/v1/teams/{team_id}/problem-sets/{set_id}/submissions"
    resp = await client.get(url, headers=member)
    assert resp.json()["code"] == 2003
    resp = await client.get(url, headers=outsider)
    assert resp.json()["code"] == 2003

    resp = await client.get(url, headers=mentor)
    body = resp.json()
    assert body["code"] == 0, resp.text
    assert body["data"]["total"] == 3  # 管理员 1 + 成员 2；比赛提交不计入
    titles = {item["problem_title"] for item in body["data"]["items"]}
    assert titles == {"题单一", "题单二"}
    assert all(item["problem_order"] in (1, 2) for item in body["data"]["items"])

    # 筛选：状态 / 题目 / 昵称
    resp = await client.get(f"{url}?status=accepted", headers=mentor)
    assert resp.json()["data"]["total"] == 2
    resp = await client.get(f"{url}?problem_id={p2}", headers=mentor)
    assert resp.json()["data"]["total"] == 1
    # 题单外题目过滤为空；非法状态 / 语言 → 1001
    resp = await client.get(f"{url}?problem_id={p3}", headers=mentor)
    assert resp.json()["data"]["total"] == 0
    resp = await client.get(f"{url}?keyword=题单成员", headers=mentor)
    assert resp.json()["data"]["total"] == 2
    resp = await client.get(f"{url}?status=bogus", headers=mentor)
    assert resp.json()["code"] == 1001
    resp = await client.get(f"{url}?language=bogus", headers=mentor)
    assert resp.json()["code"] == 1001

    # ---- 提交详情：仅团队管理者可见 ----
    for sid in private_ids:
        assert (await client.get(f"{url}/{sid}", headers=mentor)).json()["code"] == 3001
        assert (await client.get(f"/api/v1/submissions/{sid}", headers=member)).json()["code"] == 0
    detail_url = f"{url}/{member_ac}"
    resp = await client.get(detail_url, headers=member)
    assert resp.json()["code"] == 2003
    resp = await client.get(detail_url, headers=mentor)
    body = resp.json()
    assert body["code"] == 0, resp.text
    assert body["data"]["id"] == member_ac
    assert body["data"]["code"] == "int main() {}"

    # 题单外题目的提交 / 比赛提交不属该题单 → 3001
    for excluded in (outside, contest_submission):
        resp = await client.get(f"{url}/{excluded}", headers=mentor)
        assert resp.json()["code"] == 3001

    # ---- 当前页题目次数：与排行榜及提交列表相同的练习口径 ----
    # 同一用户再次 AC 应计作第二次通过，人数不能替代通过次数。
    await _seed_submission(team_id=team_id, email="boardmember@pigeonoj.dev",
                           problem_id=p1, status="accepted")
    # 个人练习与排队提交测试：只有本团队练习计入总提交数。
    await _seed_submission(email="boardmember@pigeonoj.dev", problem_id=p2,
                           status="accepted", context_type="personal")
    await _seed_submission(team_id=team_id, email="boardmember@pigeonoj.dev",
                           problem_id=p2, status="pending")
    departed = await _user_headers(client, "boarddeparted@pigeonoj.dev", "退出成员")
    assert (await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=departed)).json()["code"] == 0
    await _approve_all(client, team_id, mentor)
    await _seed_submission(team_id=team_id, email="boarddeparted@pigeonoj.dev",
                           problem_id=p2, status="accepted")
    assert (await client.post(f"/api/v1/teams/{team_id}/exit", headers=departed)).json()["code"] == 0

    zero = await _seed_problem("零提交题")
    unavailable = await _seed_problem("历史不可访问题")
    set_url = f"/api/v1/teams/{team_id}/problem-sets/{set_id}"
    assigned = await client.put(
        f"{set_url}/items",
        json={"items": [{"problem_id": pid, "sort_order": index}
                        for index, pid in enumerate([p1, p2, zero, unavailable])]},
        headers=mentor,
    )
    assert assigned.json()["code"] == 0, assigned.text
    await _seed_submission(team_id=team_id, email="boardmember@pigeonoj.dev",
                           problem_id=unavailable, status="accepted")
    async with SessionLocal() as db:
        archived_problem = await db.get(Problem, uuid_mod.UUID(unavailable))
        archived_problem.status = "archived"
        await db.commit()

    for headers in (member, mentor):
        response = await client.get(set_url, headers=headers)
        assert response.json()["code"] == 0, response.text
        rows = {item["problem_id"]: item for item in response.json()["data"]["items"]}
        assert (rows[p1]["submission_count"], rows[p1]["accepted_count"]) == (3, 3)
        assert (rows[p2]["submission_count"], rows[p2]["accepted_count"]) == (2, 0)
        assert (rows[zero]["submission_count"], rows[zero]["accepted_count"]) == (0, 0)
        assert rows[unavailable]["unavailable"] is True
        assert (rows[unavailable]["submission_count"], rows[unavailable]["accepted_count"]) == (None, None)
        # 分页时每页仅返回相应题目的准确统计，个人作答状态仍保持原口径。
        response = await client.get(f"{set_url}?page=2&page_size=1", headers=headers)
        assert response.json()["code"] == 0, response.text
        item, = response.json()["data"]["items"]
        assert item["problem_id"] == p2
        assert (item["submission_count"], item["accepted_count"]) == (2, 0)

    assert (await client.get(set_url, headers=outsider)).json()["code"] == 2003
    assert (await client.get(set_url, headers=departed)).json()["code"] == 2003
    resp = await client.get(f"{url}/{uuid_mod.uuid4()}", headers=mentor)
    assert resp.json()["code"] == 3001