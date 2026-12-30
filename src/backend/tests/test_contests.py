"""比赛模块集成测试（docs/contracts.md §9）。

覆盖：建赛权限与时间校验、报名窗口、赛内访问窗口、ACM/IOI 计分与榜单条件更新、
自动封榜、手动解冻重算（解冻必须人工）、提交记录窗口、赛制快照与原生计分、赛后补题不计榜单。
"""
from __future__ import annotations

import urllib.parse
import uuid as uuid_mod
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.enums import RuleType
from app.models.contest import Contest, ContestProblem, ContestRanking, ContestRegistration
from app.models.judge import Submission, SubmissionTestCaseResult
from app.models.problem import Problem, ProblemTag, ProblemTagRelation, TestCase
from app.models.user import User
from app.rpc.judge_jobs import CaseOutcome, JudgeOutcome, apply_job_result

from .conftest import DEMO_USERS, api_login, register_user

TEST_ADMIN_EMAIL = next(email for email, _, _, roles in DEMO_USERS if "admin" in roles)




def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _contest_payload(
    *, problems: list[dict], start_offset: int = -3600, end_offset: int = 3600,
    reg_start_offset: int = -7200, reg_end_offset: int = -600,
    freeze_before_end: int = 0, rule: str = "ACM",
) -> dict:
    """时间窗口默认：已开赛 1h、1h 后结束、报名已截止（便于直接赛内提交）。

    freeze_before_end：封榜提前秒数（换算为绝对 freeze_time 时刻；0 = 不封榜）。
    """
    now = datetime.now(timezone.utc)
    start = now + timedelta(seconds=start_offset)
    end = now + timedelta(seconds=end_offset)
    payload = {
        "title": "测试比赛",
        "rule_type": rule,
        "start_time": _iso(start),
        "end_time": _iso(end),
        "register_start_time": _iso(now + timedelta(seconds=reg_start_offset)),
        "register_end_time": _iso(now + timedelta(seconds=reg_end_offset)),
        "problems": problems,
    }
    if freeze_before_end:
        payload["freeze_time"] = _iso(end - timedelta(seconds=freeze_before_end))
    return payload


async def _get_contest_id(client: httpx.AsyncClient, manager: dict) -> str:
    rows = (await client.get("/api/v1/contests")).json()["data"]["items"]
    return rows[0]["id"]


async def _seed_problem(
    title: str, *, status: str = "published", visibility: str = "public",
    owner_email: str = TEST_ADMIN_EMAIL,
) -> str:
    """种子题目：published 需带 verified_at（CHECK 约束）。"""
    async with SessionLocal() as db:
        uid = (
            await db.execute(select(User).where(User.email == owner_email))
        ).scalar_one().id
        problem = Problem(
            title=title,
            description="D",
            owner_id=uid,
            status=status,
            visibility=visibility,
            verified_at=datetime.now() if status == "published" else None,
        )
        db.add(problem)
        await db.commit()
        return str(problem.id)


async def test_arrange_published_global_problems(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """全站比赛可选已发布的公开题和其他人创建的私有题，草稿不可选。"""
    manager = admin_headers
    other = next(email for email, _, _, roles in DEMO_USERS if "admin" not in roles)
    private = await _seed_problem("私有赛题", visibility="private", owner_email=other)
    draft = await _seed_problem("私有草稿", visibility="private", status="draft")
    public_p = await _seed_problem("公开赛题")

    payload = _contest_payload(problems=[], start_offset=3600, end_offset=7200)
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]

    resp = await client.put(
        f"/api/v1/contests/{cid}",
        json={"problems": [{"problem_id": public_p}, {"problem_id": private}]},
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text

    resp = await client.put(
        f"/api/v1/contests/{cid}",
        json={"problems": [{"problem_id": draft}]},
        headers=manager,
    )
    assert resp.json()["code"] == 1001

    resp = await client.get(f"/api/v1/contests/{cid}/problems/search", headers=manager)
    assert resp.json()["code"] == 0, resp.text
    titles = {it["title"] for it in resp.json()["data"]["items"]}
    assert "公开赛题" in titles
    assert "私有赛题" in titles
    assert "私有草稿" not in titles

    # 关键字过滤
    resp = await client.get(
        f"/api/v1/contests/{cid}/problems/search?keyword=公开赛", headers=manager
    )
    titles = {it["title"] for it in resp.json()["data"]["items"]}
    assert titles == {"公开赛题"}

    # 普通用户调搜索端点 → 2003
    resp = await client.get(f"/api/v1/contests/{cid}/problems/search", headers=user_headers)
    assert resp.json()["code"] == 2003


async def test_create_requires_manager_role(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """普通用户建赛 → 2003；admin 建 → 0（tutor 已下线），字母自动分配。"""
    p1 = await _seed_problem("比赛题一")
    p2 = await _seed_problem("比赛题二")
    resp = await client.post(
        "/api/v1/contests", json=_contest_payload(problems=[{"problem_id": p1}]), headers=user_headers
    )
    assert resp.json()["code"] == 2003

    manager = admin_headers
    resp = await client.post(
        "/api/v1/contests",
        json=_contest_payload(problems=[{"problem_id": p1}, {"problem_id": p2, "score": 100}]),
        headers=manager,
    )
    body = resp.json()
    assert body["code"] == 0, resp.text
    assert body["data"]["problem_count"] == 2

    # 时间非法（报名截止晚于结束）→ 1001
    bad = _contest_payload(problems=[])
    bad["register_end_time"] = bad["end_time"]
    bad["end_time"] = _iso(datetime.now(timezone.utc) - timedelta(hours=1))
    resp = await client.post("/api/v1/contests", json=bad, headers=manager)
    assert resp.json()["code"] == 1001


async def test_user_cannot_manage_others_contests(client: httpx.AsyncClient, admin_headers, user_headers) -> None:
    """管理边界（docs/architecture.md §5）：普通用户对他人比赛——

    详情 can_manage=false；编辑 / 公告 / 编排搜索 → 2003；admin 创建的比赛自身可正常编辑。
    """
    manager = admin_headers
    p1 = await _seed_problem("他人比赛题")

    # admin 建赛
    resp = await client.post(
        "/api/v1/contests", json=_contest_payload(problems=[{"problem_id": p1}]), headers=manager
    )
    assert resp.json()["code"] == 0, resp.text
    cid = resp.json()["data"]["id"]

    # 普通用户：详情 can_manage=false
    detail = (await client.get(f"/api/v1/contests/{cid}", headers=user_headers)).json()["data"]
    assert detail["can_manage"] is False
    # 编辑 / 公告 / 编排搜索 → 2003
    resp = await client.put(
        f"/api/v1/contests/{cid}",
        json=_contest_payload(problems=[{"problem_id": p1}]),
        headers=user_headers,
    )
    assert resp.json()["code"] == 2003
    resp = await client.put(
        f"/api/v1/contests/{cid}/announcement", json={"announcement": "越权公告"}, headers=user_headers
    )
    assert resp.json()["code"] == 2003
    resp = await client.get(
        f"/api/v1/contests/{cid}/problems/search?keyword=x", headers=user_headers
    )
    assert resp.json()["code"] == 2003

    # 管理者（admin）建赛后可正常编辑
    resp = await client.put(
        f"/api/v1/contests/{cid}/announcement", json={"announcement": "官方公告"}, headers=manager
    )
    assert resp.json()["code"] == 0, resp.text
    detail = (await client.get(f"/api/v1/contests/{cid}", headers=manager)).json()["data"]
    assert detail["can_manage"] is True


async def test_admin_manage_list(client: httpx.AsyncClient, user_headers, admin_headers) -> None:
    """GET /admin/contests 管理视图：admin 全量；普通用户 2003（tutor 已下线）。"""
    manager = admin_headers
    p1 = await _seed_problem("管理视图题")

    resp = await client.post(
        "/api/v1/contests", json=_contest_payload(problems=[{"problem_id": p1}]), headers=manager
    )
    assert resp.json()["code"] == 0, resp.text
    own_cid = resp.json()["data"]["id"]

    # 普通用户 → 2003
    resp = await client.get("/api/v1/admin/contests", headers=user_headers)
    assert resp.json()["code"] == 2003

    # admin：全量（本测试共 1 场）
    resp = await client.get("/api/v1/admin/contests", headers=manager)
    assert resp.json()["code"] == 0, resp.text
    data = resp.json()["data"]
    assert data["total"] == 1
    assert data["items"][0]["id"] == own_cid

    # keyword 过滤
    resp = await client.get("/api/v1/admin/contests?keyword=测试比赛", headers=manager)
    assert resp.json()["data"]["total"] == 1

    # contest_type 过滤：缺省全量（1 场公开）；显式 public / team
    resp = await client.get("/api/v1/admin/contests?contest_type=public", headers=manager)
    assert resp.json()["data"]["total"] == 1
    resp = await client.get("/api/v1/admin/contests?contest_type=team", headers=manager)
    assert resp.json()["data"]["total"] == 0


async def test_contest_list_queries_defer_large_fields(client: httpx.AsyncClient) -> None:
    """比赛列表不读公告正文；提交记录列表不读代码，详情仍为全量加载。"""
    from sqlalchemy import inspect

    from app.repositories.contest import ContestRepository
    from app.repositories.contest_submission import ContestSubmissionQueryRepository

    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == TEST_ADMIN_EMAIL))).scalar_one().id
        now = datetime.now(timezone.utc)
        contest = Contest(
            title="延迟字段比赛", description="比赛简介", announcement="长公告正文",
            owner_id=uid, contest_type="public", rule_type="ACM",
            start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=1),
            register_start_time=now - timedelta(hours=2), register_end_time=now - timedelta(minutes=10),
        )
        problem = Problem(
            title="延迟字段题", description="D", owner_id=uid,
            status="published", visibility="public", verified_at=now,
        )
        db.add_all([contest, problem])
        await db.flush()
        submission = Submission(
            user_id=uid, problem_id=problem.id, contest_id=contest.id,
            submit_type="contest", language="cpp17", code="int main(){}", status="accepted",
        )
        db.add(submission)
        await db.commit()
        contest_id, problem_id, submission_id = contest.id, problem.id, submission.id

    async with SessionLocal() as db:
        repo = ContestRepository(db)
        public, total = await repo.list_public(page=1, page_size=20, status=None)
        assert total == 1 and len(public) == 1
        assert "announcement" in inspect(public[0]).unloaded
        assert "description" not in inspect(public[0]).unloaded  # ContestSummary 需要简介
        assert public[0].description == "比赛简介"
        managed, _ = await repo.list_manage(page=1, page_size=20, status=None)
        assert len(managed) == 1
        assert "announcement" in inspect(managed[0]).unloaded

    async with SessionLocal() as db:
        query = ContestSubmissionQueryRepository(db)
        records, total = await query.list_records_with_users(
            contest_id, page=1, page_size=20,
        )
        assert total == 1
        assert "code" in inspect(records[0][0]).unloaded
        accepted = await query.list_accepted_submissions(contest_id, uid, problem_id)
        assert len(accepted) == 1
        assert "code" in inspect(accepted[0]).unloaded

    async with SessionLocal() as db:
        detail = await ContestSubmissionQueryRepository(db).get_contest_submission(
            contest_id, submission_id
        )
        assert detail is not None
        assert "code" not in inspect(detail).unloaded


async def test_register_window(client: httpx.AsyncClient, user_headers, admin_headers) -> None:
    """报名窗口：未开始/已截止 → 3002；窗口内 → 0；重复 → 3003。"""
    p1 = await _seed_problem("报名题")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1}],
        start_offset=3600, end_offset=7200,
        reg_start_offset=0, reg_end_offset=1800,
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]

    # 名称关键字搜索（列表中心 keyword 过滤）
    resp = await client.get("/api/v1/contests?keyword=测试")
    items = resp.json()["data"]["items"]
    assert any(it["id"] == cid for it in items)
    resp = await client.get("/api/v1/contests?keyword=不存在的比赛名")
    assert all(it["id"] != cid for it in resp.json()["data"]["items"])

    # 比赛未开始且已报名 → 题目不可见（2003）
    resp = await client.post(f"/api/v1/contests/{cid}/register", headers=user_headers)
    assert resp.json()["code"] == 0
    resp = await client.get(f"/api/v1/contests/{cid}/problems", headers=user_headers)
    assert resp.json()["code"] == 2003
    resp = await client.get(f"/api/v1/contests/{cid}/problems/{p1}", headers=user_headers)
    assert resp.json()["code"] == 2003
    # 赛前响应不得携带题目数据（详情 problems 为空）
    detail = (await client.get(f"/api/v1/contests/{cid}", headers=user_headers)).json()["data"]
    assert detail["can_view_problems"] is False
    assert detail["problems"] == []

    # 赛前管理者（创建者 / admin）可看题（列表 + 详情），与详情 can_view_problems 口径一致
    resp = await client.get(f"/api/v1/contests/{cid}/problems", headers=manager)
    assert resp.json()["code"] == 0, resp.text
    assert [it["problem_id"] for it in resp.json()["data"]] == [p1]
    resp = await client.get(f"/api/v1/contests/{cid}/problems/{p1}", headers=manager)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(f"/api/v1/contests/{cid}/problems", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    manager_detail = (await client.get(f"/api/v1/contests/{cid}", headers=manager)).json()["data"]
    assert manager_detail["can_view_problems"] is True
    assert (await client.post(f"/api/v1/contests/{cid}/register", headers=user_headers)).json()["code"] == 3003
    assert manager_detail["can_submit"] is True and manager_detail["can_test"] is True
    url = f"/api/v1/contests/{cid}"
    body = {"language": "cpp17", "code": "int main(){}"}
    issue = f"{url}/problems/{p1}/submissions"
    assert (await client.post(issue, json=body, headers=user_headers)).json()["code"] == 2003
    result = await client.post(issue, json=body, headers=manager)
    assert result.json()["code"] == 0, result.text
    sid = result.json()["data"]["submission_id"]
    items = (await client.get(url + "/submissions", headers=manager)).json()["data"]["items"]
    assert items[0]["contest_phase"] == "pre"
    from app.models.judge import Submission
    from app.repositories.contest_submission import ContestSubmissionQueryRepository
    async with SessionLocal() as db:
        contest = await db.get(Contest, uuid_mod.UUID(cid))
        sub = await db.get(Submission, uuid_mod.UUID(sid))
        assert sub.problem_title_snapshot == (await db.get(Problem, uuid_mod.UUID(p1))).title
        sub.status = "accepted"
        contest.start_time = datetime.now(timezone.utc) - timedelta(hours=2)
        contest.end_time = datetime.now(timezone.utc) - timedelta(hours=1)
        contest.register_start_time = contest.start_time
        contest.register_end_time = contest.start_time
        await db.commit()
        assert not await ContestSubmissionQueryRepository(db).list_contest_submissions(contest.id)
    stale = await client.post(issue + "?test_only=true", json=body, headers=manager)
    assert stale.json()["code"] == 3002
    records = await client.get(url + "/submissions", headers=user_headers)
    assert records.json()["data"]["total"] == 0
    assert (await client.get(url + "/submissions/" + sid, headers=user_headers)).json()["code"] == 3001


async def test_contest_access_and_submission_flow(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """赛内访问：未报名 2003 / 已报名可看题、交题；赛后自动补题标记。"""
    p1 = await _seed_problem("赛内题")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1, "score": 100}],
        start_offset=-600, end_offset=3600, reg_start_offset=-1200, reg_end_offset=-300,
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]

    # 未报名看题 → 2003
    resp = await client.get(f"/api/v1/contests/{cid}/problems", headers=user_headers)
    assert resp.json()["code"] == 2003

    # 报名已截止 → 3002；管理员直接改报名（测试便捷：直接插行）
    resp = await client.post(f"/api/v1/contests/{cid}/register", headers=user_headers)
    assert resp.json()["code"] == 3002
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=uuid_mod.UUID(cid), user_id=uid))
        await db.commit()

    # 看题 + 题目详情统一入口
    resp = await client.get(f"/api/v1/contests/{cid}/problems", headers=user_headers)
    assert resp.json()["code"] == 0
    assert resp.json()["data"][0]["letter"] == "A"
    resp = await client.get(f"/api/v1/contests/{cid}/problems/{p1}", headers=user_headers)
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["id"] == p1

    # 交题（未结束 → 正式比赛提交）
    resp = await client.post(
        f"/api/v1/contests/{cid}/problems/{p1}/submissions",
        json={"language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    async with SessionLocal() as db:
        row = (await db.execute(select(Contest).where(Contest.id == uuid_mod.UUID(cid)))).scalar_one()
        from app.models.judge import Submission

        sub = (await db.execute(select(Submission).where(Submission.contest_id == row.id))).scalar_one()
        assert sub.submit_type == "contest"
        assert sub.contest_phase == "official"
        assert sub.problem_title_snapshot == "赛内题"


async def test_contest_detail_problem_solved(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """详情题目 solved 作答状态（docs/contracts.md §9）：仅统计本场比赛提交
    （AC=true / 尝试未过=false / 未交=null），练习通过不计入本场；列表端点同口径。"""
    p1 = await _seed_problem("状态题一")
    p2 = await _seed_problem("状态题二")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1}, {"problem_id": p2}],
        start_offset=-600, end_offset=3600, reg_start_offset=-1200, reg_end_offset=-300,
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]
    async with SessionLocal() as db:
        uid = (
            await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))
        ).scalar_one().id
        db.add(ContestRegistration(contest_id=uuid_mod.UUID(cid), user_id=uid))
        await db.commit()

    def solved_map(items: list[dict]) -> dict:
        return {it["problem_id"]: it["solved"] for it in items}

    def stats_map(items: list[dict]) -> dict:
        return {
            it["problem_id"]: (it["accepted_count"], it["submission_count"])
            for it in items
        }

    # 无提交 → 全 null；匿名不在看题窗口，题目列表为空
    detail = (await client.get(f"/api/v1/contests/{cid}", headers=user_headers)).json()["data"]
    assert solved_map(detail["problems"]) == {p1: None, p2: None}
    assert stats_map(detail["problems"]) == {p1: (0, 0), p2: (0, 0)}
    anon = (await client.get(f"/api/v1/contests/{cid}")).json()["data"]
    assert anon["problems"] == []

    # 本场交题未判完（pending = 已尝试）→ false
    resp = await client.post(
        f"/api/v1/contests/{cid}/problems/{p1}/submissions",
        json={"language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    detail = (await client.get(f"/api/v1/contests/{cid}", headers=user_headers)).json()["data"]
    assert solved_map(detail["problems"]) == {p1: False, p2: None}
    assert stats_map(detail["problems"]) == {p1: (0, 1), p2: (0, 0)}

    # 本场 p1 AC → true；练习渠道 AC p2 不计入本场 → 仍 null
    async with SessionLocal() as db:
        contest_sub = (
            await db.execute(
                select(Submission).where(
                    Submission.contest_id == uuid_mod.UUID(cid),
                    Submission.problem_id == uuid_mod.UUID(p1),
                )
            )
        ).scalar_one()
        contest_sub.status = "accepted"
        await db.commit()
    practice = await client.post(
        "/api/v1/submissions",
        json={"problem_id": p2, "language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )
    assert practice.json()["code"] == 0, practice.text
    async with SessionLocal() as db:
        practice_sub = (
            await db.execute(
                select(Submission).where(
                    Submission.problem_id == uuid_mod.UUID(p2),
                    Submission.submit_type == "practice",
                )
            )
        ).scalar_one()
        practice_sub.status = "accepted"
        await db.commit()
    detail = (await client.get(f"/api/v1/contests/{cid}", headers=user_headers)).json()["data"]
    assert solved_map(detail["problems"]) == {p1: True, p2: None}
    assert stats_map(detail["problems"]) == {p1: (1, 1), p2: (0, 0)}

    # 题目列表端点同口径
    problems = (
        await client.get(f"/api/v1/contests/{cid}/problems", headers=user_headers)
    ).json()["data"]
    assert solved_map(problems) == {p1: True, p2: None}
    assert stats_map(problems) == {p1: (1, 1), p2: (0, 0)}


async def test_contest_after_end_open_to_unregistered(
    client: httpx.AsyncClient, user_headers, admin_headers
) -> None:
    """赛后开放（第 2 / 6 条）：未报名登录用户可看公开题、可补题（contest_phase、不计榜单）；
    编排进来的私有题对其按不存在处理（3001），不泄漏私有题存在性。"""
    p_pub = await _seed_problem("赛后公开题")
    p_priv = await _seed_problem("赛后私有题", visibility="private")
    payload = _contest_payload(
        problems=[{"problem_id": p_pub}, {"problem_id": p_priv}],
        start_offset=-7200, end_offset=-60,  # 已结束
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    cid = resp.json()["data"]["id"]

    # 详情：未报名可看题、可交题，但题目列表仅公开题（私有题过滤）
    detail = (await client.get(f"/api/v1/contests/{cid}", headers=user_headers)).json()["data"]
    assert detail["can_view_problems"] is True
    assert detail["can_submit"] is True
    assert [it["problem_id"] for it in detail["problems"]] == [p_pub]

    # 列表端点同样仅公开题
    problems = (
        await client.get(f"/api/v1/contests/{cid}/problems", headers=user_headers)
    ).json()["data"]
    assert [it["problem_id"] for it in problems] == [p_pub]

    # 赛内题面：公开题可读，私有题按不存在（3001）
    assert (await client.get(f"/api/v1/contests/{cid}/problems/{p_pub}", headers=user_headers)).json()["code"] == 0
    assert (await client.get(f"/api/v1/contests/{cid}/problems/{p_priv}", headers=user_headers)).json()["code"] == 3001

    # 补题：公开题放行且标记 contest_phase、不落榜单；私有题拒绝（3001）
    resp = await client.post(
        f"/api/v1/contests/{cid}/problems/{p_pub}/submissions",
        json={"language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0, resp.text
    assert (await client.post(
        f"/api/v1/contests/{cid}/problems/{p_priv}/submissions",
        json={"language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )).json()["code"] == 3001
    async with SessionLocal() as db:
        uid = (
            await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))
        ).scalar_one().id
        sub = (
            await db.execute(
                select(Submission).where(
                    Submission.contest_id == uuid_mod.UUID(cid), Submission.user_id == uid
                )
            )
        ).scalar_one()
        assert sub.submit_type == "contest"
        assert sub.contest_phase == "post"
        assert (
            await db.execute(
                select(ContestRanking).where(
                    ContestRanking.contest_id == uuid_mod.UUID(cid),
                    ContestRanking.user_id == uid,
                )
            )
        ).first() is None


async def test_contest_submissions_visibility(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """提交记录窗口（第 7 条）：管理角色随时可见（含比赛期间）；
    比赛期间参赛者仅看自己的提交，赛后向所有登录用户开放（含未报名者）。"""
    p1 = await _seed_problem("记录窗口题")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1}],
        start_offset=-600, end_offset=3600, reg_start_offset=-1200, reg_end_offset=-300,
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=uuid_mod.UUID(cid), user_id=uid))
        await db.commit()

    resp = await client.post(
        f"/api/v1/contests/{cid}/problems/{p1}/submissions",
        json={"language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0
    submission_id = resp.json()["data"]["submission_id"]

    route = f"/api/v1/contests/{cid}"
    detail = (await client.get(route, headers=user_headers)).json()["data"]
    assert detail["submissions_scope"] == "own"
    assert datetime.fromisoformat(detail["server_now"]).tzinfo is not None
    assert (await client.get(route, headers=manager)).json()["data"]["submissions_scope"] == "all"
    assert (await client.get(route)).json()["data"]["submissions_scope"] == "denied"

    # 比赛期间：管理角色可见列表与详情；参赛者可见自己的提交
    resp = await client.get(f"/api/v1/contests/{cid}/submissions", headers=manager)
    assert resp.json()["code"] == 0, resp.text
    items = resp.json()["data"]["items"]
    assert len(items) == 1 and items[0]["letter"] == "A"
    assert items[0]["problem_title"] == "记录窗口题"
    resp = await client.get(f"/api/v1/contests/{cid}/submissions/{submission_id}", headers=manager)
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["problem_title"] == "记录窗口题"
    resp = await client.get(f"/api/v1/contests/{cid}/submissions", headers=user_headers)
    assert resp.json()["code"] == 0
    assert [r["id"] for r in resp.json()["data"]["items"]] == [submission_id]
    resp = await client.get(f"/api/v1/contests/{cid}/submissions/{submission_id}", headers=user_headers)
    assert resp.json()["code"] == 0

    # 赛后：已报名与未报名的登录用户均可见列表与详情
    async with SessionLocal() as db:
        row = await db.get(Contest, uuid_mod.UUID(cid))
        row.end_time = datetime.now(timezone.utc) - timedelta(seconds=60)
        await db.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/submissions", headers=user_headers)
    assert resp.json()["code"] == 0, resp.text
    items = resp.json()["data"]["items"]
    assert len(items) == 1 and items[0]["letter"] == "A" and items[0]["score"] == 0
    assert items[0]["user_id"] == str(uid)
    resp = await client.get(f"/api/v1/contests/{cid}/submissions/{submission_id}", headers=user_headers)
    assert resp.json()["code"] == 0
    resp = await client.get(f"/api/v1/contests/{cid}/submissions", headers=manager)
    assert resp.json()["code"] == 0
    assert (await client.get(route, headers=user_headers)).json()["data"]["submissions_scope"] == "all"
    # 未报名（新注册用户）→ 赛后可见
    other = None
    email = "outsider@pigeonoj.dev"
    await register_user(client, email)
    other_token = await api_login(client, email, "Pass@123")
    other = {"Authorization": f"Bearer {other_token}"}
    resp = await client.get(f"/api/v1/contests/{cid}/submissions", headers=other)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(f"/api/v1/contests/{cid}/submissions/{submission_id}", headers=other)
    assert resp.json()["code"] == 0, resp.text

    # 筛选：昵称关键字 / 语言 / 状态 / 题目
    resp = await client.get(
        f"/api/v1/contests/{cid}/submissions?keyword={urllib.parse.quote('普通')}",
        headers=user_headers,
    )
    assert resp.json()["data"]["total"] == 1
    resp = await client.get(
        f"/api/v1/contests/{cid}/submissions?keyword={urllib.parse.quote('不存在')}",
        headers=user_headers,
    )
    assert resp.json()["data"]["total"] == 0
    resp = await client.get(
        f"/api/v1/contests/{cid}/submissions?language=cpp17", headers=user_headers
    )
    assert resp.json()["data"]["total"] == 1
    resp = await client.get(
        f"/api/v1/contests/{cid}/submissions?language=python3.12", headers=user_headers
    )
    assert resp.json()["data"]["total"] == 0
    resp = await client.get(
        f"/api/v1/contests/{cid}/submissions?status=accepted", headers=user_headers
    )
    assert resp.json()["data"]["total"] == 0
    resp = await client.get(
        f"/api/v1/contests/{cid}/submissions?problem_id={p1}", headers=user_headers
    )
    assert resp.json()["data"]["total"] == 1
    resp = await client.get(
        f"/api/v1/contests/{cid}/submissions?problem_id={uuid_mod.uuid4()}",
        headers=user_headers,
    )
    assert resp.json()["data"]["total"] == 0


async def test_acm_ranking_and_manual_unfreeze(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """ACM：错误提交计 attempts、首次 AC 计罚时、封榜冻结更新、手动解冻重算。"""
    p1 = await _seed_problem("ACM 榜单题")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1}],
        start_offset=-7200, end_offset=3600, reg_start_offset=-10800, reg_end_offset=-5400,
        freeze_before_end=600, rule="ACM",
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = uuid_mod.UUID(resp.json()["data"]["id"])
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=cid, user_id=uid))
        await db.commit()
    service_headers = user_headers
    # 两次错误提交（必须先于封榜 cutoff，才能进入封榜快照）
    for _ in range(2):
        resp = await client.post(
            f"/api/v1/contests/{cid}/problems/{p1}/submissions",
            json={"language": "cpp17", "code": "int main(){}"},
            headers=service_headers,
        )
        assert resp.json()["code"] == 0

    # 提交已发生在 cutoff 之前；手动置冻结，封榜快照应包含这两条
    async with SessionLocal() as db:
        row = await db.get(Contest, cid)
        row.end_time = datetime.now(timezone.utc) + timedelta(seconds=300)
        row.freeze_time = datetime.now(timezone.utc)  # 封榜时间同步（约束 + 立即入封榜窗口）
        await db.commit()

    # 模拟判题终态：错误 → attempts=2；再 AC → penalty = 分钟差 + 2×20
    async with SessionLocal() as db:
        from app.models.judge import Submission

        subs = list((await db.execute(select(Submission).where(Submission.contest_id == cid))).scalars())
        for s in subs:
            s.status = "wrong_answer"
        await db.commit()
        from app.rpc import judge_jobs  # noqa: F401 - 保证模块已导入

        from app.services.contest import ContestService

        async with SessionLocal() as db2:
            for s in subs:
                await ContestService(db2).update_ranking_on_result(s, "wrong_answer")
            await db2.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    board = resp.json()["data"]
    assert board["rows"][0]["cells"][0]["attempts"] == 2

    # 触发自动封榜（结束前 5min < 10min 窗口）
    async with SessionLocal() as db:
        from app.services.contest import ContestService

        async with SessionLocal() as db2:
            await ContestService(db2).transition()
    resp = await client.get(f"/api/v1/contests/{cid}", headers=user_headers)
    assert resp.json()["data"]["board_frozen"] is True

    # 冻结期间错误提交不更新榜单
    async with SessionLocal() as db:
        from app.models.judge import Submission
        from app.services.contest import ContestService

        async with SessionLocal() as db2:
            sub = (await db.execute(select(Submission).where(Submission.contest_id == cid))).scalars().first()
            s2 = Submission(
                user_id=sub.user_id, problem_id=sub.problem_id, language="cpp17", code="x",
                submit_type="contest", contest_id=cid, status="wrong_answer",
            )
            db2.add(s2)
            await db2.commit()
            await ContestService(db2).update_ranking_on_result(s2, "wrong_answer")
            await db2.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    assert resp.json()["data"]["rows"][0]["cells"][0]["attempts"] == 2  # 冻结未变

    # 赛中（running）禁止解冻（3002）：封榜是赛时公平机制
    resp = await client.post(f"/api/v1/contests/{cid}/unfreeze", headers=manager)
    body = resp.json()
    assert body["code"] == 3002, body

    # 比赛结束后才可手动解冻：重算（2 错误 + 1 冻结期错误 → attempts=3）并解除冻结
    async with SessionLocal() as db:
        row = await db.get(Contest, cid)
        row.end_time = datetime.now(timezone.utc) - timedelta(seconds=1)
        row.freeze_time = row.end_time  # 约束：freeze_time <= end_time
        row.status = "finished"
        await db.commit()
    resp = await client.post(f"/api/v1/contests/{cid}/unfreeze", headers=manager)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["board_frozen"] is False
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    assert resp.json()["data"]["rows"][0]["cells"][0]["attempts"] == 3

    # 非管理角色解冻 → 2003
    resp = await client.post(f"/api/v1/contests/{cid}/unfreeze", headers=user_headers)
    assert resp.json()["code"] == 2003


async def test_ioi_default_score_when_unset(admin_headers, client: httpx.AsyncClient) -> None:
    """IOI 编排未配置分值 → 落库默认 100；ACM 恒 0（无单题分值语义）。"""
    manager = admin_headers
    p1 = await _seed_problem("IOI 默认分题")
    p2 = await _seed_problem("ACM 默认分题")

    resp = await client.post(
        "/api/v1/contests",
        json=_contest_payload(problems=[{"problem_id": p1}], rule="IOI"),
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text
    ioi_cid = resp.json()["data"]["id"]

    resp = await client.post(
        "/api/v1/contests",
        json=_contest_payload(problems=[{"problem_id": p2}], rule="ACM"),
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text
    acm_cid = resp.json()["data"]["id"]

    resp = await client.get(f"/api/v1/contests/{ioi_cid}", headers=manager)
    assert resp.json()["data"]["problems"][0]["score"] == 100, resp.text
    resp = await client.get(f"/api/v1/contests/{acm_cid}", headers=manager)
    assert resp.json()["data"]["problems"][0]["score"] == 0


async def test_ioi_ranking_takes_max_score(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """IOI：每题取历史最高分，多次提交不互相覆盖。"""
    p1 = await _seed_problem("IOI 榜单题")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1, "score": 100}],
        start_offset=-7200, end_offset=3600, reg_start_offset=-10800, reg_end_offset=-5400,
        rule="IOI",
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = uuid_mod.UUID(resp.json()["data"]["id"])
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=cid, user_id=uid))
        await db.commit()

    from app.models.judge import Submission
    from app.services.contest import ContestService
    async with SessionLocal() as db:
        async with SessionLocal() as db2:
            for score, status in ((30, "wrong_answer"), (80, "wrong_answer"), (55, "wrong_answer")):
                s = Submission(
                    user_id=uid, problem_id=uuid_mod.UUID(p1), language="cpp17", code="x",
                    submit_type="contest", contest_id=cid, status=status, score=score,
                )
                db2.add(s)
                await db2.flush()
                await ContestService(db2).update_ranking_on_result(s, status)
            await db2.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    assert resp.json()["data"]["rows"][0]["total_score"] == 80


async def test_board_cache_and_invalidation(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """榜单 Redis 读缓存：命中不回源；判题回写 / 封榜 / 解冻主动失效；TTL 按场景分级。"""
    from app.core.redis import RANK_CONTEST_KEY_PREFIX, get_redis

    p1 = await _seed_problem("缓存榜题")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1, "score": 100}],
        start_offset=-7200, end_offset=3600, reg_start_offset=-10800, reg_end_offset=-5400,
        rule="IOI",
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    assert resp.json()["code"] == 0, resp.text
    cid = uuid_mod.UUID(resp.json()["data"]["id"])
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=cid, user_id=uid))
        await db.commit()

    from app.services.contest import ContestService

    # 首次回写（缓存尚不存在，失效为无操作）
    async with SessionLocal() as db2:
        s = Submission(
            user_id=uid, problem_id=uuid_mod.UUID(p1), language="cpp17", code="x",
            submit_type="contest", contest_id=cid, status="wrong_answer", score=80,
        )
        db2.add(s)
        await db2.flush()
        await ContestService(db2).update_ranking_on_result(s, "wrong_answer")
        await db2.commit()

    r = await get_redis()
    key = f"{RANK_CONTEST_KEY_PREFIX}{cid}:live"

    # 进行中：未命中回源并回填进行中 TTL（须 > 前端 15s 轮询间隔，令轮询命中缓存）
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    board = resp.json()["data"]
    assert board["rows"][0]["total_score"] == 80
    ttl = await r.ttl(key)
    assert 15 < ttl <= 20, f"running ttl={ttl}"

    # 绕过服务直改数据库（无失效）→ 缓存命中返回旧值
    async with SessionLocal() as db:
        row = (await db.execute(select(ContestRanking).where(ContestRanking.contest_id == cid))).scalar_one()
        row.score = 100
        await db.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    assert resp.json()["data"]["rows"][0]["total_score"] == 80

    # 判题回写主动失效 → 回源取到新值（IOI 取历史最高分）
    async with SessionLocal() as db2:
        s2 = Submission(
            user_id=uid, problem_id=uuid_mod.UUID(p1), language="cpp17", code="x",
            submit_type="contest", contest_id=cid, status="wrong_answer", score=90,
        )
        db2.add(s2)
        await db2.flush()
        await ContestService(db2).update_ranking_on_result(s2, "wrong_answer")
        await db2.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    # 只改了物化榜单（100），正式提交事实最高仍为 90；回写应纠正派生值。
    assert resp.json()["data"]["rows"][0]["total_score"] == 90

    # 封榜（transition）生成只读快照；普通榜切到 frozen 缓存（24h），实时榜仍更新
    async with SessionLocal() as db:
        row = await db.get(Contest, cid)
        row.freeze_time = datetime.now(timezone.utc)
        freeze_at = row.freeze_time
        await db.commit()
    async with SessionLocal() as db:
        await ContestService(db).transition()
        await db.commit()
    async with SessionLocal() as db:
        row = await db.get(Contest, cid)
        assert row.frozen_at == freeze_at  # cutoff 用配置的 freeze_time，不受调度延迟影响
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    assert resp.json()["data"]["board_frozen"] is True
    frozen_ttl = await r.ttl(f"{RANK_CONTEST_KEY_PREFIX}{cid}:frozen")
    assert frozen_ttl > 86000, f"frozen ttl={frozen_ttl}"

    # 完赛 + 手动解冻（重算回填）→ 终榜使用有限 TTL
    async with SessionLocal() as db:
        row = await db.get(Contest, cid)
        row.end_time = datetime.now(timezone.utc) - timedelta(seconds=1)
        row.freeze_time = row.end_time  # 约束：freeze_time <= end_time
        await db.commit()
    async with SessionLocal() as db:
        await ContestService(db).transition()
        await db.commit()
    resp = await client.post(f"/api/v1/contests/{cid}/unfreeze", headers=manager)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    board = resp.json()["data"]
    assert board["board_frozen"] is False
    assert 0 < await r.ttl(key) <= 300


async def test_contest_rule_type_snapshot_and_after_contest(
    admin_headers,
    client: httpx.AsyncClient, user_headers
) -> None:
    """赛制快照进提交行（submissions.rule_type）；赛后补题 allowed 且不计榜单。"""
    p1 = await _seed_problem("限分题")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1}],
        start_offset=-7200, end_offset=-3600, reg_start_offset=-10800, reg_end_offset=-5400,
        rule="ACM",
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = uuid_mod.UUID(resp.json()["data"]["id"])
    # 比赛已结束（transition 推进状态）
    async with SessionLocal() as db:
        from app.services.contest import ContestService

        async with SessionLocal() as db2:
            await ContestService(db2).transition()
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=cid, user_id=uid))
        await db.commit()

    # 赛后补题（已结束仍可交，contest_phase=post）
    resp = await client.post(
        f"/api/v1/contests/{cid}/problems/{p1}/submissions",
        json={"language": "cpp17", "code": "int main(){}"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 0
    async with SessionLocal() as db:
        from app.models.judge import Submission

        sub = (await db.execute(select(Submission).where(Submission.contest_id == cid))).scalar_one()
        assert sub.contest_phase == "post"
        # 赛制快照：创建时从所属比赛写入提交行，判题计分按快照派生
        assert sub.rule_type == "ACM"
        # 补题不进榜单
        from app.services.contest import ContestService

        async with SessionLocal() as db2:
            await ContestService(db2).update_ranking_on_result(sub, "accepted")
            await db2.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    assert resp.json()["data"]["rows"] == []


async def _seed_case_data(storage, problem_id, *, count: int = 2) -> list[str]:
    """题目补 2 个生效测试点（判题数据写入 fake storage），返回 case_id 列表。"""
    case_ids = [uuid_mod.uuid4() for _ in range(count)]
    async with SessionLocal() as db:
        problem = await db.get(Problem, uuid_mod.UUID(problem_id))
        problem.active_case_ids = [str(c) for c in case_ids]
        problem.case_status = "ok"
        for index, case_id in enumerate(case_ids, start=1):
            db.add(TestCase(
                id=case_id, problem_id=problem.id, name=f"c{index}",
                input_oss_id=f"cases/{case_id}.in",
                expected_output_oss_id=f"cases/{case_id}.out", sort_order=index,
            ))
        await db.commit()
    for case_id in case_ids:
        storage.store[f"cases/{case_id}.in"] = (b"1\n", "text/plain")
        storage.store[f"cases/{case_id}.out"] = (b"2\n", "text/plain")
    return [str(c) for c in case_ids]


async def _seed_contest_with_problem(problem_id: str, *, rule: str, score: int = 100) -> str:
    """直接落库：running 比赛 + 单题编排（IOI 单题分值 score）。"""
    async with SessionLocal() as db:
        owner = (await db.execute(select(User).where(User.email == TEST_ADMIN_EMAIL))).scalar_one()
        now = datetime.now(timezone.utc)
        contest = Contest(
            title="原生赛制计分赛", owner_id=owner.id, rule_type=rule,
            contest_type="public", start_time=now - timedelta(hours=1),
            end_time=now + timedelta(hours=1),
            register_start_time=now - timedelta(hours=2),
            register_end_time=now - timedelta(minutes=30), status="running",
        )
        db.add(contest)
        await db.flush()
        db.add(ContestProblem(contest_id=contest.id, problem_id=uuid_mod.UUID(problem_id),
                              letter="A", sort_order=0, score=score))
        await db.commit()
        return str(contest.id)


async def _seed_judging_contest_submission(problem_id: str, contest_id: str, *, rule: str) -> str:
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        sub = Submission(user_id=uid, problem_id=uuid_mod.UUID(problem_id),
                         language="cpp17", code="int main(){}", submit_type="contest",
                         contest_id=uuid_mod.UUID(contest_id), rule_type=rule, status="judging",
                         dispatch_token="tok")
        db.add(sub)
        await db.commit()
        return str(sub.id)


async def test_acm_binary_scoring_with_short_circuit(fake_storage) -> None:
    """ACM 原生二值计分 + 短路（docs/contracts.md §10.5）：

    - 首个测试点失败（节点短路只回传 1 个点）→ 总分 0，仅落已执行点；
    - 全部通过 → 总分 = 单题满分（比赛配置），测试点行不携带分值。
    """
    p1 = await _seed_problem("ACM 二值题")
    case_ids = await _seed_case_data(fake_storage, p1)
    cid = await _seed_contest_with_problem(p1, rule=RuleType.ACM)

    # 短路：节点在点 2 失败后停止，仅回传点 1（accepted）与点 2（wrong_answer）
    sid = await _seed_judging_contest_submission(p1, cid, rule=RuleType.ACM)
    outcome = JudgeOutcome(
        submission_id=sid, status="wrong_answer", time_used_ms=10, memory_used_kb=1024,
        error_message=None,
        dispatch_token="tok",
        cases=(
            CaseOutcome(test_case_id=case_ids[0], status="accepted",
                        time_used_ms=10, memory_used_kb=1024, output=b"2\n"),
            CaseOutcome(test_case_id=case_ids[1], status="wrong_answer",
                        time_used_ms=10, memory_used_kb=1024, output=b"3\n"),
        ),
    )
    async with SessionLocal() as db:
        assert await apply_job_result(db, outcome, storage=fake_storage) is True
    async with SessionLocal() as db:
        sub = await db.get(Submission, uuid_mod.UUID(sid))
        assert sub.score == 0 and sub.status == "wrong_answer"
        rows = list((await db.execute(
            select(SubmissionTestCaseResult).where(SubmissionTestCaseResult.submission_id == sub.id)
        )).scalars())
        assert len(rows) == 2
        assert all(r.score == 0 for r in rows)  # ACM 测试点不设分值

    # 全部通过 → 总分 = 满分 100（ACM 二值）
    sid = await _seed_judging_contest_submission(p1, cid, rule=RuleType.ACM)
    outcome = JudgeOutcome(
        submission_id=sid, status="accepted", time_used_ms=10, memory_used_kb=1024,
        error_message=None,
        dispatch_token="tok",
        cases=tuple(
            CaseOutcome(test_case_id=cid_case, status="accepted",
                        time_used_ms=10, memory_used_kb=1024, output=b"2\n")
            for cid_case in case_ids
        ),
    )
    async with SessionLocal() as db:
        await apply_job_result(db, outcome, storage=fake_storage)
    async with SessionLocal() as db:
        sub = await db.get(Submission, uuid_mod.UUID(sid))
        assert sub.score == 100 and sub.status == "accepted"


async def test_ioi_partial_scoring_unchanged(fake_storage) -> None:
    """IOI 原生部分计分：2 点过 1 点 = 50（满分 100 均分），通过点带分值。"""
    p1 = await _seed_problem("IOI 部分题")
    case_ids = await _seed_case_data(fake_storage, p1)
    cid = await _seed_contest_with_problem(p1, rule=RuleType.IOI)

    sid = await _seed_judging_contest_submission(p1, cid, rule=RuleType.IOI)
    outcome = JudgeOutcome(
        submission_id=sid, status="wrong_answer", time_used_ms=10, memory_used_kb=1024,
        error_message=None,
        dispatch_token="tok",
        cases=(
            CaseOutcome(test_case_id=case_ids[0], status="accepted",
                        time_used_ms=10, memory_used_kb=1024, output=b"2\n"),
            CaseOutcome(test_case_id=case_ids[1], status="wrong_answer",
                        time_used_ms=10, memory_used_kb=1024, output=b"3\n"),
        ),
    )
    async with SessionLocal() as db:
        await apply_job_result(db, outcome, storage=fake_storage)
    async with SessionLocal() as db:
        sub = await db.get(Submission, uuid_mod.UUID(sid))
        assert sub.score == 50 and sub.status == "wrong_answer"



async def test_board_cell_accepted_submissions(client: httpx.AsyncClient, user_headers) -> None:
    """榜单单格成功提交（赛后开放）：仅该 (选手, 题目) 比赛内 AC（不含补题）；比赛期间对所有人隐藏。"""
    p1 = await _seed_problem("榜单格题")
    cid = await _seed_contest_with_problem(p1, rule=RuleType.IOI)
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=uuid_mod.UUID(cid), user_id=uid))
        common = dict(
            user_id=uid, problem_id=uuid_mod.UUID(p1), language="cpp17", code="x",
            submit_type="contest", contest_id=uuid_mod.UUID(cid), rule_type="IOI",
        )
        db.add(Submission(**common, status="wrong_answer"))
        db.add(Submission(**common, status="wrong_answer"))
        ac = Submission(**common, status="accepted")
        db.add(ac)
        db.add(Submission(**common, status="accepted", contest_phase="post"))  # 补题不算「当时」
        await db.commit()
        ac_id, uid_str = str(ac.id), str(uid)

    base = f"/api/v1/contests/{cid}/board/{uid_str}/{p1}/accepted"
    # 比赛期间：所有人不可见（2003）
    resp = await client.get(base, headers=user_headers)
    assert resp.json()["code"] == 2003
    # 结束比赛
    async with SessionLocal() as db:
        row = await db.get(Contest, uuid_mod.UUID(cid))
        row.end_time = datetime.now(timezone.utc) - timedelta(minutes=5)
        await db.commit()
    # 已报名：只含比赛内 AC（1 条），带 letter 映射
    resp = await client.get(base, headers=user_headers)
    assert resp.json()["code"] == 0, resp.text
    items = resp.json()["data"]
    assert len(items) == 1 and items[0]["id"] == ac_id and items[0]["letter"] == "A"
    assert items[0]["problem_title"] == "榜单格题"
    assert items[0]["user_id"] == uid_str
    # 未报名用户 → 赛后可见
    email = "celloutsider@pigeonoj.dev"
    await register_user(client, email)
    token = await api_login(client, email, "Pass@123")
    resp = await client.get(base, headers={"Authorization": f"Bearer {token}"})
    assert resp.json()["code"] == 0, resp.text
    # 题目不在该比赛 → 404
    other_p = await _seed_problem("不在赛内的题")
    resp = await client.get(
        f"/api/v1/contests/{cid}/board/{uid_str}/{other_p}/accepted", headers=user_headers
    )
    assert resp.json()["code"] == 3001

async def test_status_guard_blocks_structural_update(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """赛时守卫：running 后 PUT 结构性字段一律 3002；description/logo 同被拒（非白名单语义）。"""
    manager = admin_headers
    payload = _contest_payload(problems=[])
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]
    # 驱动周期任务：start_time 已过 → running
    async with SessionLocal() as db:
        from app.services.contest import ContestService

        await ContestService(db).transition()
        await db.commit()
    # 比赛开始后 → 结构性字段拒绝
    resp = await client.put(
        f"/api/v1/contests/{cid}",
        json={"problems": [], "title": "赛中改名"},
        headers=manager,
    )
    assert resp.json()["code"] == 3002, resp.text
    resp = await client.put(
        f"/api/v1/contests/{cid}", json={"description": "赛中改说明"}, headers=manager
    )
    assert resp.json()["code"] == 3002, resp.text


async def test_announcement_roundtrip(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """公告：赛时可改、详情透出、置空清除；非管理角色 2003。"""
    manager = admin_headers
    payload = _contest_payload(problems=[])
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]

    resp = await client.put(
        f"/api/v1/contests/{cid}/announcement",
        json={"announcement": "注意：B 题数据已修正"},
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text

    detail = (await client.get(f"/api/v1/contests/{cid}")).json()["data"]
    assert detail["announcement"] == "注意：B 题数据已修正"
    assert detail["announcement_updated_at"] is not None

    # The editor's full-width first-line spaces must survive persistence.
    indented = "\u3000\u3000Indented paragraph"
    resp = await client.put(
        f"/api/v1/contests/{cid}/announcement",
        json={"announcement": " \n" + indented + " \n"},
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text
    detail = (await client.get(f"/api/v1/contests/{cid}")).json()["data"]
    assert detail["announcement"] == indented

    resp = await client.put(
        f"/api/v1/contests/{cid}/announcement",
        json={"announcement": " \n ordinary \n"},
        headers=manager,
    )
    assert resp.json()["code"] == 0, resp.text
    detail = (await client.get(f"/api/v1/contests/{cid}")).json()["data"]
    assert detail["announcement"] == "ordinary"

    # 置空 = 清除
    resp = await client.put(
        f"/api/v1/contests/{cid}/announcement", json={"announcement": "\u3000 \n\u3000"}, headers=manager
    )
    assert resp.json()["code"] == 0
    detail = (await client.get(f"/api/v1/contests/{cid}")).json()["data"]
    assert detail["announcement"] is None

    # 非管理角色 → 2003
    resp = await client.put(
        f"/api/v1/contests/{cid}/announcement", json={"announcement": "x"}, headers=user_headers
    )
    assert resp.json()["code"] == 2003


async def _start_contest(_cid: str) -> None:
    async with SessionLocal() as db:
        from app.services.contest import ContestService

        await ContestService(db).transition()
        await db.commit()


async def test_extend_running_contest(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """延时：进行中可把结束时间推后；更早 / 赛前 / 非管理分别 1001 / 3002 / 2003。"""
    manager = admin_headers
    payload = _contest_payload(problems=[])
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]
    await _start_contest(cid)

    detail = (await client.get(f"/api/v1/contests/{cid}")).json()["data"]
    current_end = datetime.fromisoformat(detail["end_time"].replace("Z", "+00:00"))
    later = current_end + timedelta(minutes=30)

    resp = await client.post(
        f"/api/v1/contests/{cid}/extend", json={"end_time": _iso(later)}, headers=manager
    )
    assert resp.json()["code"] == 0, resp.text
    assert datetime.fromisoformat(resp.json()["data"]["end_time"].replace("Z", "+00:00")) == later

    earlier = current_end - timedelta(minutes=5)
    resp = await client.post(
        f"/api/v1/contests/{cid}/extend", json={"end_time": _iso(earlier)}, headers=manager
    )
    assert resp.json()["code"] == 1001

    resp = await client.post(
        f"/api/v1/contests/{cid}/extend", json={"end_time": _iso(later + timedelta(hours=1))},
        headers=user_headers,
    )
    assert resp.json()["code"] == 2003

    future = _contest_payload(
        problems=[], start_offset=3600, end_offset=7200, reg_start_offset=0, reg_end_offset=1800,
    )
    resp = await client.post("/api/v1/contests", json=future, headers=manager)
    scheduled_id = resp.json()["data"]["id"]
    resp = await client.post(
        f"/api/v1/contests/{scheduled_id}/extend",
        json={"end_time": _iso(datetime.now(timezone.utc) + timedelta(hours=3))},
        headers=manager,
    )
    assert resp.json()["code"] == 3002


async def _finish_contest(cid: str) -> None:
    """把进行中的比赛推进到已结束（end_time 改到过去后走状态机）。"""
    async with SessionLocal() as db:
        contest = await db.get(Contest, uuid_mod.UUID(cid))
        contest.end_time = datetime.now(timezone.utc) - timedelta(minutes=1)
        await db.commit()
        from app.services.contest import ContestService

        await ContestService(db).transition()
        await db.commit()


async def test_extend_finished_contest_rejected(admin_headers, client: httpx.AsyncClient) -> None:
    """结束即终态：已结束的比赛不可延时（3002），不再重开。"""
    manager = admin_headers
    payload = _contest_payload(problems=[])
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]
    await _start_contest(cid)
    await _finish_contest(cid)

    detail = (await client.get(f"/api/v1/contests/{cid}")).json()["data"]
    assert detail["status"] == "finished"

    resp = await client.post(
        f"/api/v1/contests/{cid}/extend",
        json={"end_time": _iso(datetime.now(timezone.utc) + timedelta(hours=1))},
        headers=manager,
    )
    assert resp.json()["code"] == 3002


async def test_delay_start_scheduled_contest(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """赛前延迟开赛：开始 / 结束 / 封榜整体后移；非管理 2003；已开赛 3002。"""
    manager = admin_headers
    payload = _contest_payload(
        problems=[], start_offset=3600, end_offset=7200,
        reg_start_offset=0, reg_end_offset=1800, freeze_before_end=1800,
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]
    before = resp.json()["data"]

    resp = await client.post(
        f"/api/v1/contests/{cid}/delay-start", json={"minutes": 15}, headers=manager
    )
    assert resp.json()["code"] == 0, resp.text
    after = resp.json()["data"]

    def _parse(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    delta = timedelta(minutes=15)
    assert _parse(after["start_time"]) - _parse(before["start_time"]) == delta
    assert _parse(after["end_time"]) - _parse(before["end_time"]) == delta
    assert _parse(after["freeze_time"]) - _parse(before["freeze_time"]) == delta

    # 非管理角色 → 2003
    resp = await client.post(
        f"/api/v1/contests/{cid}/delay-start", json={"minutes": 15}, headers=user_headers
    )
    assert resp.json()["code"] == 2003

    # 已开赛 → 3002（延长结束请走 extend）
    running_id = (await client.post(
        "/api/v1/contests", json=_contest_payload(problems=[]), headers=manager
    )).json()["data"]["id"]
    await _start_contest(running_id)
    resp = await client.post(
        f"/api/v1/contests/{running_id}/delay-start", json={"minutes": 15}, headers=manager
    )
    assert resp.json()["code"] == 3002


async def test_freeze_time_adjust_and_immediate_freeze(
    admin_headers,
    client: httpx.AsyncClient, user_headers
) -> None:
    """封榜时间：未封榜可改 / 取消；调到过去立即封榜；已封榜再改 3002。"""
    manager = admin_headers
    payload = _contest_payload(problems=[], freeze_before_end=1800)
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]
    await _start_contest(cid)

    detail = (await client.get(f"/api/v1/contests/{cid}")).json()["data"]
    end = datetime.fromisoformat(detail["end_time"].replace("Z", "+00:00"))
    start = datetime.fromisoformat(detail["start_time"].replace("Z", "+00:00"))
    new_freeze = end - timedelta(minutes=10)

    resp = await client.put(
        f"/api/v1/contests/{cid}/freeze-time", json={"freeze_time": _iso(new_freeze)}, headers=manager
    )
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["board_frozen"] is False

    resp = await client.put(
        f"/api/v1/contests/{cid}/freeze-time", json={"freeze_time": None}, headers=manager
    )
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["freeze_time"] is None

    past = datetime.now(timezone.utc) - timedelta(seconds=1)
    if not (start < past <= end):
        past = start + timedelta(seconds=1)
    resp = await client.put(
        f"/api/v1/contests/{cid}/freeze-time", json={"freeze_time": _iso(past)}, headers=manager
    )
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["board_frozen"] is True

    resp = await client.put(
        f"/api/v1/contests/{cid}/freeze-time", json={"freeze_time": _iso(new_freeze)}, headers=manager
    )
    assert resp.json()["code"] == 3002

    resp = await client.put(
        f"/api/v1/contests/{cid}/freeze-time", json={"freeze_time": _iso(new_freeze)},
        headers=user_headers,
    )
    assert resp.json()["code"] == 2003


async def test_scoreboard_show_reveal_order(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """滚榜：揭晓序列按「最终名次从差到好」生成，快照榜为起点、最终榜为终点。"""
    p1 = await _seed_problem("滚榜题 A")
    p2 = await _seed_problem("滚榜题 B")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1}, {"problem_id": p2}],
        start_offset=-7200, end_offset=600, reg_start_offset=-10800, reg_end_offset=-5400,
        freeze_before_end=300, rule="ACM",
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = uuid_mod.UUID(resp.json()["data"]["id"])
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=cid, user_id=uid))
        await db.commit()

    # 选手：封榜前对 A 提交一次错误（回写榜单 → 快照中可见 attempts=1）。
    # created_at 必须显式钉在过去：用默认 now() 时，与下面 freeze_time 的先后
    # 取决于两段代码之间是否跨越整秒，会让「封榜前」这条落进封榜期（历史 flake）。
    frozen_moment = datetime.now(timezone.utc) - timedelta(minutes=1)
    async with SessionLocal() as db:
        from app.services.contest import ContestService

        sub = Submission(
            user_id=uid, problem_id=p1, language="cpp17", code="x",
            submit_type="contest", contest_id=cid, status="wrong_answer",
            created_at=frozen_moment - timedelta(minutes=1),
        )
        db.add(sub)
        await db.commit()
        await ContestService(db).update_ranking_on_result(sub, "wrong_answer")
        await db.commit()
    # 封榜时刻固定为 frozen_moment，触发 transition 记录 frozen_at
    async with SessionLocal() as db:
        row = await db.get(Contest, cid)
        row.freeze_time = frozen_moment
        await db.commit()
    async with SessionLocal() as db:
        from app.services.contest import ContestService

        await ContestService(db).transition()
        await db.commit()

    # 冻结期间的提交：先错后对（时间戳锚在封榜时刻之后，与执行耗时无关）。
    # 与判题链路一致地回写实时榜：下面 reveal=true 的真实榜读 contest_rankings，
    # 只插 submissions 不写回榜的话真实榜不会包含封榜期成绩。
    async with SessionLocal() as db:
        from app.services.contest import ContestService

        wrong = Submission(
            user_id=uid, problem_id=p1, language="cpp17", code="x",
            submit_type="contest", contest_id=cid, status="wrong_answer",
            created_at=frozen_moment + timedelta(seconds=5),
        )
        accepted = Submission(
            user_id=uid, problem_id=p1, language="cpp17", code="AC",
            submit_type="contest", contest_id=cid, status="accepted",
            score=100, created_at=frozen_moment + timedelta(seconds=15),
        )
        db.add_all([wrong, accepted])
        await db.commit()
        service = ContestService(db)
        await service.update_ranking_on_result(wrong, "wrong_answer")
        await service.update_ranking_on_result(accepted, "accepted")
        await db.commit()

    resp = await client.get(f"/api/v1/contests/{cid}/scoreboard-show", headers=manager)
    body = resp.json()
    assert body["code"] == 0, body
    data = body["data"]
    assert data["board_frozen"] is True
    assert data["frozen_at"] is not None

    # 快照榜：A 格展示封榜时刻前成绩（未 AC、封榜前 1 次错误，正常可见）；
    # 最终榜：A 通过（attempts=2，1 冻结期错误）
    base_cell = data["base_rows"][0]["cells"][0]
    final_cell = data["final_rows"][0]["cells"][0]
    assert base_cell["accepted"] is False and base_cell["is_frozen"] is False
    assert base_cell["attempts"] == 1
    assert final_cell["accepted"] is True

    # 揭晓序列：全部属于 user（唯一参赛者），AC 在最后一步
    steps = data["steps"]
    assert [s["problem_id"] for s in steps] == [p1, p1], f"steps={steps!r}"
    assert [s["accepted"] for s in steps] == [False, True]
    assert steps[-1]["penalty"] > 0
    # 最终榜与序列终态一致：封榜前 1 错 + 冻结期 1 错
    assert final_cell["attempts"] == 2

    # 封榜后普通选手的「我的成绩」行也取封榜快照，不暴露封榜期真实成绩
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    assert resp.json()["code"] == 0, resp.text
    board_data = resp.json()["data"]
    assert board_data["board_frozen"] is True
    assert board_data["rows"][0]["cells"][0]["accepted"] is False
    assert board_data["me"] is not None
    assert board_data["me"]["rank"] == 1
    assert board_data["me"]["cells"][0]["accepted"] is False
    assert board_data["me"]["cells"][0]["attempts"] == 1

    # 逐题统计与榜单同口径：普通用户截断在封榜边界，管理角色看全量
    def contest_stats(items: list[dict]) -> dict:
        return {
            it["problem_id"]: (it["accepted_count"], it["submission_count"])
            for it in items
        }

    detail = (await client.get(f"/api/v1/contests/{cid}", headers=user_headers)).json()["data"]
    assert contest_stats(detail["problems"])[p1] == (0, 1)
    manager_detail = (await client.get(f"/api/v1/contests/{cid}", headers=manager)).json()["data"]
    assert contest_stats(manager_detail["problems"])[p1] == (1, 3)

    # 管理角色 reveal=true 看真实榜（含封榜期成绩）；普通用户 reveal=true 2003
    resp = await client.get(
        f"/api/v1/contests/{cid}/board?reveal=true", headers=manager
    )
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["rows"][0]["cells"][0]["accepted"] is True
    resp = await client.get(
        f"/api/v1/contests/{cid}/board?reveal=true", headers=user_headers
    )
    assert resp.json()["code"] == 2003

    # 非管理角色 → 2003
    resp = await client.get(f"/api/v1/contests/{cid}/scoreboard-show", headers=user_headers)
    assert resp.json()["code"] == 2003


async def test_scoreboard_show_rejects_ioi(admin_headers, client: httpx.AsyncClient) -> None:
    """滚榜仅支持 ACM：IOI 比赛直接 3002（前端入口同步禁用）。"""
    p1 = await _seed_problem("滚榜 IOI 题")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1}],
        start_offset=-7200, end_offset=600, reg_start_offset=-10800, reg_end_offset=-5400,
        freeze_before_end=300, rule="IOI",
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = resp.json()["data"]["id"]

    resp = await client.get(f"/api/v1/contests/{cid}/scoreboard-show", headers=manager)
    assert resp.json()["code"] == 3002, resp.text


async def test_scoreboard_show_starts_from_freeze_prefix_only(
    admin_headers,
    client: httpx.AsyncClient, user_headers
) -> None:
    """未封榜也以「封榜时刻前的提交」为起点：起点不得等于终点，否则揭晓会重复计数。

    这里不触发 transition（board_frozen=False），frozen_at 缺失 → 回退 freeze_time；
    封榜前 1 错在 base，封榜后 1 错 1 对进入 steps，steps 累计尝试数不越过终局。
    """
    p1 = await _seed_problem("滚榜起点题")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1}],
        start_offset=-7200, end_offset=600, reg_start_offset=-10800, reg_end_offset=-5400,
        freeze_before_end=300, rule="ACM",
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = uuid_mod.UUID(resp.json()["data"]["id"])
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=cid, user_id=uid))
        await db.commit()

    # freeze_time 拉到过去，构造「封榜时刻已过但 transition 未跑」的状态
    async with SessionLocal() as db:
        row = await db.get(Contest, cid)
        row.freeze_time = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()

    now = datetime.now(timezone.utc)
    async with SessionLocal() as db:
        db.add(Submission(
            user_id=uid, problem_id=p1, language="cpp17", code="x",
            submit_type="contest", contest_id=cid, status="wrong_answer",
            created_at=now - timedelta(minutes=5),
        ))
        db.add(Submission(
            user_id=uid, problem_id=p1, language="cpp17", code="x",
            submit_type="contest", contest_id=cid, status="wrong_answer",
            created_at=now + timedelta(seconds=5),
        ))
        db.add(Submission(
            user_id=uid, problem_id=p1, language="cpp17", code="AC",
            submit_type="contest", contest_id=cid, status="accepted",
            score=100, created_at=now + timedelta(seconds=15),
        ))
        await db.commit()

    resp = await client.get(f"/api/v1/contests/{cid}/scoreboard-show", headers=manager)
    body = resp.json()
    assert body["code"] == 0, body
    data = body["data"]
    assert data["board_frozen"] is False

    base_cell = data["base_rows"][0]["cells"][0]
    final_cell = data["final_rows"][0]["cells"][0]
    # 起点只含封榜前那次错误；终点含封榜期 1 错 + 1 对
    assert base_cell["accepted"] is False
    assert base_cell["attempts"] == 1
    assert final_cell["accepted"] is True
    assert final_cell["attempts"] == 2

    steps = data["steps"]
    assert [s["accepted"] for s in steps] == [False, True]
    # 部分演化 ⊆ 终局
    assert [s["attempts"] for s in steps] == [2, 2]
    # 最终榜首过时刻带上（滚榜一血判定用）
    assert final_cell["accepted_at"] is not None


async def test_frozen_snapshot_counts_pre_freeze_late_result(
    admin_headers,
    client: httpx.AsyncClient, user_headers
) -> None:
    """封榜只统计封榜时刻前的榜单：封榜前提交的迟到终态计入，封榜后提交不计。"""
    from app.services.contest import ContestService

    p1 = await _seed_problem("封榜时刻边界题")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1}],
        start_offset=-7200, end_offset=3600, reg_start_offset=-10800, reg_end_offset=-5400,
        rule="ACM",
    )
    resp = await client.post("/api/v1/contests", json=payload, headers=manager)
    cid = uuid_mod.UUID(resp.json()["data"]["id"])
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=cid, user_id=uid))
        await db.commit()

    # 拨快封榜时间并驱动 transition，记录 frozen_at
    async with SessionLocal() as db:
        row = await db.get(Contest, cid)
        row.freeze_time = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()
    async with SessionLocal() as db:
        await ContestService(db).transition()
        await db.commit()
    async with SessionLocal() as db:
        frozen_at = (await db.get(Contest, cid)).frozen_at
        assert frozen_at is not None

    # 封榜前提交、封榜后才出终态：按 Submission.created_at 判定，计入封榜快照
    async with SessionLocal() as db:
        late = Submission(
            user_id=uid, problem_id=uuid_mod.UUID(p1), language="cpp17", code="AC",
            submit_type="contest", contest_id=cid, status="accepted", score=100,
            created_at=frozen_at - timedelta(seconds=5),
        )
        db.add(late)
        await db.commit()
        await ContestService(db).update_ranking_on_result(late, "accepted")
        await db.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    cell = resp.json()["data"]["rows"][0]["cells"][0]
    assert cell["accepted"] is True and cell["is_frozen"] is False
    assert cell["attempts"] == 0
    frozen_penalty = cell["penalty"]

    # 封榜后提交：提交时刻晚于 frozen_at，不入榜（快照保持不变）
    async with SessionLocal() as db:
        after = Submission(
            user_id=uid, problem_id=uuid_mod.UUID(p1), language="cpp17", code="AC",
            submit_type="contest", contest_id=cid, status="accepted", score=100,
            created_at=frozen_at + timedelta(seconds=5),
        )
        db.add(after)
        await db.commit()
        await ContestService(db).update_ranking_on_result(after, "accepted")
        await db.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/board", headers=user_headers)
    cell = resp.json()["data"]["rows"][0]["cells"][0]
    assert cell["penalty"] == frozen_penalty and cell["attempts"] == 0

async def _attach_tag(problem_id: str, name: str) -> None:
    async with SessionLocal() as db:
        tag = ProblemTag(name=name, status="active")
        db.add(tag)
        await db.flush()
        db.add(ProblemTagRelation(problem_id=uuid_mod.UUID(problem_id), tag_id=tag.id))
        await db.commit()



async def test_contest_problem_hides_tags_until_finished(admin_headers, client: httpx.AsyncClient, user_headers) -> None:
    """比赛未结束时比赛题目详情不返回标签，避免泄漏解法方向；结束后恢复。"""
    p1 = await _seed_problem("标签题")
    await _attach_tag(p1, "动态规划")
    manager = admin_headers
    payload = _contest_payload(
        problems=[{"problem_id": p1}],
        start_offset=-600, end_offset=3600,
        reg_start_offset=-1200, reg_end_offset=-300,
    )
    cid = (await client.post("/api/v1/contests", json=payload, headers=manager)).json()["data"]["id"]
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one().id
        db.add(ContestRegistration(contest_id=uuid_mod.UUID(cid), user_id=uid))
        await db.commit()

    resp = await client.get(f"/api/v1/contests/{cid}/problems/{p1}", headers=user_headers)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["tags"] == []

    async with SessionLocal() as db:
        row = (await db.execute(select(Contest).where(Contest.id == uuid_mod.UUID(cid)))).scalar_one()
        row.status = "finished"
        await db.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/problems/{p1}", headers=user_headers)
    assert resp.json()["data"]["tags"] == []  # 持久状态提前更新不能开放标签

    async with SessionLocal() as db:
        row = await db.get(Contest, uuid_mod.UUID(cid))
        row.status = "running"  # 巡检还没更新，但服务器时间已进入赛后
        row.end_time = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()
    resp = await client.get(f"/api/v1/contests/{cid}/problems/{p1}", headers=user_headers)
    assert resp.json()["code"] == 0, resp.text
    assert [t["name"] for t in resp.json()["data"]["tags"]] == ["动态规划"]


@pytest.mark.parametrize("rule", ["ACM", "IOI"])
async def test_virtual_contest(client, admin_headers, user_headers, rule):
    pid = await _seed_problem("Virtual")
    payload = _contest_payload(problems=[{"problem_id": pid}], start_offset=-7200,
                               end_offset=-60, rule=rule, freeze_before_end=600)
    logo = "https://example.test/contest-logo.png" if rule == "ACM" else None
    if logo:
        payload["logo"] = logo
    response = await client.post("/api/v1/contests", json=payload, headers=admin_headers)
    cid = response.json()["data"]["id"]
    base = f"/api/v1/contests/{cid}"
    url = base + "/virtual-sessions"
    assert (await client.get(url, headers=user_headers)).json()["data"]["active"] is None
    start = await client.post(url, headers=user_headers)
    sid = start.json()["data"]["id"]
    assert start.json()["data"]["logo"] == logo
    path = f"{url}/{sid}"
    invite = (await client.get(path, headers=admin_headers)).json()["data"]
    assert not invite["joined"] and invite["detail"]["can_register"]
    assert not invite["detail"]["problems"] and not invite["rows"] and invite["me"] is None
    repeated = (await client.post(url, headers=user_headers)).json()
    assert repeated["code"] == 0 and repeated["data"]["id"] == sid
    problem = f"{path}/problems/{pid}"
    detail = (await client.get(problem, headers=user_headers)).json()["data"]
    assert not detail["tags"] and not detail["can_view_editorial"]
    body = {"language": "cpp17", "code": "int main(){}"}
    result = await client.post(problem + "/submissions", headers=user_headers, json=body)
    record = result.json()["data"]["submission_id"]
    assert (await client.get(f"{base}/submissions/{record}", headers=admin_headers)).json()["code"] == 3001
    assert (await client.get(f"{base}/submissions", headers=user_headers)).json()["data"]["total"] == 0
    assert (await client.get(f"{path}/submissions/{record}", headers=user_headers)).json()["code"] == 0
    from app.models.contest import VirtualSession
    async with SessionLocal() as db:
        session = await db.get(VirtualSession, uuid_mod.UUID(sid))
        contest = await db.get(Contest, session.contest_id)
        # A second participant submits before freeze, then another submission after freeze.
        for minute in [30, 112]:
            db.add(Submission(user_id=contest.owner_id, contest_id=contest.id,
                              problem_id=uuid_mod.UUID(pid), language="cpp17", code="",
                              status="wrong_answer", submit_type="contest", rule_type=rule,
                              created_at=contest.start_time + timedelta(minutes=minute)))
        await db.commit()
    assert len((await client.get(path, headers=user_headers)).json()["data"]["rows"]) == 1
    async with SessionLocal() as db:
        session = await db.get(VirtualSession, uuid_mod.UUID(sid))
        session.start_time -= timedelta(seconds=7000)
        session.end_time -= timedelta(seconds=7000)
        sub = await db.get(Submission, uuid_mod.UUID(record))
        assert sub.problem_title_snapshot == "Virtual"
        sub.status = "accepted"
        sub.score = 100
        sub.created_at = session.start_time + timedelta(minutes=8)
        await db.commit()
    state = (await client.get(path, headers=user_headers)).json()["data"]
    assert state["frozen"] and state["me"]["solved"] == 1
    assert len(state["rows"]) == 2 and state["rows"][1]["cells"][0]["attempts"] == 1
    assert state["me"]["total_penalty" if rule == "ACM" else "total_score"] == (8 if rule == "ACM" else 100)
    # Admin reads never join a room or merge the original contest into its board.
    admin_root = "/api/v1/admin/virtual-sessions"
    room = f"{admin_root}/{sid}"
    for endpoint in (admin_root, room, room + "/submissions"):
        assert (await client.get(endpoint, headers=user_headers)).json()["code"] == 2003
    for keyword in (sid[:8], state["me"]["nickname"]):
        result = await client.get(admin_root, headers=admin_headers, params={
            "keyword": keyword, "contest_type": "public", "status": "running", "page_size": 1,
        })
        assert result.json()["code"] == 0, result.text
        summary = result.json()["data"]["items"][0]
        assert summary["id"] == sid and summary["logo"] == logo
    overview = (await client.get(room, headers=admin_headers)).json()["data"]
    assert overview["logo"] == logo
    assert overview["participant_count"] == overview["submission_count"] == 1
    assert overview["participants"][0]["user_id"] == overview["creator_id"]
    assert overview["board"]["rows"] == [state["me"]]
    assert not overview["board"]["board_frozen"]
    records = (await client.get(room + "/submissions", headers=admin_headers, params={
        "problem_id": pid, "status": "accepted", "language": "cpp17", "keyword": state["me"]["nickname"],
    })).json()["data"]
    assert records["total"] == 1 and records["items"][0]["id"] == record
    assert "code" not in records["items"][0]
    assert not (await client.get(path, headers=admin_headers)).json()["data"]["joined"]
    assert (await client.post(path + "/finish", headers=user_headers)).status_code in (404, 405)
    async with SessionLocal() as db:
        session = await db.get(VirtualSession, uuid_mod.UUID(sid))
        session.end_time = datetime.now(timezone.utc) - timedelta(seconds=1)
        await db.commit()
    assert (await client.post(problem + "/submissions", headers=user_headers, json=body)).json()["code"] == 3002
    state = (await client.get(path, headers=user_headers)).json()["data"]
    assert not state["frozen"] and not state["session"]["running"]
    assert (await client.get(base + "/board", headers=user_headers)).json()["data"]["rows"] == []
    history = await client.get("/api/v1/contests/me/virtual-sessions", headers=user_headers)
    entry = history.json()["data"]["items"][0]
    assert entry["id"] == sid
    assert entry["logo"] == logo
    assert entry["registered_count"] == 1
    if logo:
        async with SessionLocal() as db:
            contest = await db.get(Contest, uuid_mod.UUID(cid))
            contest.logo = "https://example.test/updated-contest-logo.png"
            await db.commit()
        updated = (await client.get("/api/v1/contests/me/virtual-sessions", headers=user_headers)).json()["data"]
        assert updated["items"][0]["logo"] == "https://example.test/updated-contest-logo.png"
    assert (await client.get(url, headers=user_headers)).json()["data"]["active"] is None
    again = (await client.post(url, headers=user_headers)).json()["data"]["id"]
    assert again != sid
    assert (await client.get(f"{admin_root}/{again}/submissions", headers=admin_headers)).json()["data"]["total"] == 0
    finished = (await client.get(admin_root, headers=admin_headers,
                                 params={"status": "finished", "keyword": sid})).json()["data"]
    assert finished["total"] == 1 and finished["items"][0]["id"] == sid
    async with SessionLocal() as db:
        session = await db.get(VirtualSession, uuid_mod.UUID(again))
        session.start_time -= timedelta(hours=3)
        session.end_time -= timedelta(hours=3)
        await db.commit()
    retry = f"{url}/{again}"
    assert (await client.post(f"{retry}/problems/{pid}/submissions", headers=user_headers, json=body)).json()["code"] == 3002
    ended = (await client.get(retry, headers=user_headers)).json()["data"]
    assert not ended["session"]["running"] and not ended["records"]


async def test_virtual_team_access_and_concurrent_start(client, user_headers, admin_headers):
    import asyncio
    from .conftest import create_org

    uid = (await client.get("/api/v1/users/me", headers=user_headers)).json()["data"]["id"]
    org = await create_org(client, "Virtual training", [uid])
    team = await client.post(f"/api/v1/orgs/{org}/teams", headers=user_headers,
                             json={"name": "Training"})
    tid = team.json()["data"]["id"]
    pid = await _seed_problem("Practice")
    payload = _contest_payload(problems=[{"problem_id": pid}], start_offset=-7200, end_offset=-60)
    logo = "https://example.test/team-contest-logo.png"
    payload["logo"] = logo
    contest = await client.post(f"/api/v1/teams/{tid}/contests", headers=user_headers, json=payload)
    cid = contest.json()["data"]["id"]
    root = f"/api/v1/contests/{cid}/virtual-sessions"
    assert (await client.post(root, headers=admin_headers)).json()["code"] == 2003
    starts = await asyncio.gather(*(client.post(root, headers=user_headers) for _ in range(2)))
    results = [response.json() for response in starts]
    assert all(result["code"] == 0 for result in results), results
    sid = (await client.get(root, headers=user_headers)).json()["data"]["active"]
    assert {result["data"]["id"] for result in results} == {sid}
    from app.models.contest import VirtualSession

    async with SessionLocal() as db:
        sessions = list(await db.scalars(
            select(VirtualSession).where(VirtualSession.contest_id == uuid_mod.UUID(cid))
        ))
        assert len(sessions) == 1
    listing = await client.get("/api/v1/contests/me/virtual-sessions", headers=user_headers)
    assert listing.json()["data"]["items"][0]["team_id"] == tid
    assert listing.json()["data"]["items"][0]["logo"] == logo
    response = await client.post(f"{root}/{sid}/problems/{pid}/submissions", headers=user_headers,
                                 json={"language": "cpp17", "code": "int main(){}"})
    async with SessionLocal() as db:
        submission = await db.get(Submission, uuid_mod.UUID(response.json()["data"]["submission_id"]))
        assert str(submission.context_team_id) == tid and submission.context_type == "team"
        db.add(ContestRegistration(contest_id=uuid_mod.UUID(cid), user_id=uuid_mod.UUID(uid)))
        session = await db.get(VirtualSession, uuid_mod.UUID(sid))
        session.start_time -= timedelta(hours=3)
        session.end_time -= timedelta(hours=3)
        await db.commit()
    record_id = response.json()["data"]["submission_id"]
    record_path = f"{root}/{sid}/submissions/{record_id}"
    assert (await client.get(record_path, headers=user_headers)).json()["code"] == 0

    for locked in (False, True):
        if locked:
            response = await client.delete(f"/api/v1/teams/{tid}", headers=user_headers)
            assert response.json()["code"] == 0
        for suffix in ("", "/virtual-sessions"):
            listing = await client.get("/api/v1/contests/me" + suffix, headers=user_headers)
            entry = listing.json()["data"]["items"][0]
            assert entry["locked"] is locked
            if suffix:
                assert entry["registered_count"] == (None if locked else 1)
    assert (await client.get(f"{root}/{sid}", headers=user_headers)).json()["code"] == 2003
    assert (await client.get(record_path, headers=user_headers)).json()["code"] == 2003
    detail = await client.get(f"/api/v1/teams/{tid}/contests/{cid}", headers=user_headers)
    assert detail.json()["code"] != 0

async def test_shared_virtual_schedule_and_privacy(client, admin_headers, user_headers):
    from app.models.contest import VirtualSession

    pid = await _seed_problem("Shared contest")
    payload = _contest_payload(problems=[{"problem_id": pid}], start_offset=-7260, end_offset=-60,
                               freeze_before_end=900)
    response = await client.post("/api/v1/contests", headers=admin_headers, json=payload)
    cid = response.json()["data"]["id"]
    root = f"/api/v1/contests/{cid}/virtual-sessions"
    now = datetime.now(timezone.utc)
    start = (now + timedelta(hours=4)).astimezone(timezone(timedelta(hours=8)))

    async def create(at, headers=user_headers):
        return (await client.post(root, headers=headers, json={"start_time": at.isoformat()})).json()

    assert (await create(now - timedelta(seconds=5)))["code"] == 1001
    assert (await create(start.replace(tzinfo=None)))["code"] == 1001
    session = (await create(start))["data"]
    assert session["status"] == "scheduled" and not session["running"]
    assert datetime.fromisoformat(session["end_time"]) == start + timedelta(hours=2)
    sid = session["id"]
    assert (await client.get(root, headers=user_headers)).json()["data"]["active"] == sid
    for other_start in (start + timedelta(minutes=30), start + timedelta(hours=2), now):
        repeated = await create(other_start)
        assert repeated["code"] == 0 and repeated["data"] == session
    # Different originals still use interval overlap, not the same-original creation guard.
    other = await client.post("/api/v1/contests", headers=admin_headers, json=payload)
    other_root = f'/api/v1/contests/{other.json()["data"]["id"]}/virtual-sessions'
    for gap, code in [(30, 3002), (120, 0)]:
        other_start = start + timedelta(minutes=gap)
        result = await client.post(other_root, headers=user_headers,
                                   json={"start_time": other_start.isoformat()})
        assert result.json()["code"] == code, result.text
    path = f"{root}/{sid}"
    problem = f"{path}/problems/{pid}"
    body = {"language": "cpp17", "code": "int main(){}"}

    async def state(headers, mode="auto", **projection):
        return (await client.get(path, headers=headers,
                                 params={"board": mode, **projection})).json()["data"]

    light = {"include_records": "false", "include_board": "false"}

    assert not (await state(admin_headers))["joined"]
    assert (await client.get(problem, headers=admin_headers)).json()["code"] == 3001
    for _ in range(2):
        assert (await client.post(path + "/join", headers=admin_headers)).json()["code"] == 0
    waiting = await state(user_headers)
    assert waiting["detail"]["registered_count"] == 2
    # History uses the room members, not the original contest's formal registrations.
    history = "/api/v1/contests/me/virtual-sessions"
    joined_history = (await client.get(history, headers=user_headers)).json()["data"]
    assert joined_history["total"] == 2
    by_id = {item["id"]: item["registered_count"] for item in joined_history["items"]}
    assert by_id[sid] == 2
    assert sum(by_id.values()) == 3
    page_two = (await client.get(history, headers=user_headers, params={
        "page": 2, "size": 1,
    })).json()["data"]
    assert page_two["total"] == 2 and len(page_two["items"]) == 1
    assert page_two["items"][0]["id"] == sid and page_two["items"][0]["registered_count"] == 2
    member_history = (await client.get(history, headers=admin_headers)).json()["data"]
    assert member_history["total"] == 1
    assert member_history["items"][0]["id"] == sid and member_history["items"][0]["registered_count"] == 2
    formal_detail = (await client.get(f"/api/v1/contests/{cid}", headers=user_headers)).json()["data"]
    assert formal_detail["registered_count"] == 0
    assert waiting["joined"] and not waiting["detail"]["can_submit"]
    assert not waiting["detail"]["problems"] and not waiting["rows"]
    before_start = await state(user_headers, **light)
    assert before_start["detail"]["submissions_scope"] == "denied" and not before_start["pending"]
    assert (await create(start, admin_headers))["data"]["id"] == sid
    assert (await client.get(problem, headers=admin_headers)).json()["code"] == 3002
    assert (await client.post(problem + "/submissions", headers=user_headers, json=body)).json()["code"] == 3002
    async with SessionLocal() as db:
        session = await db.get(VirtualSession, uuid_mod.UUID(sid))
        session.start_time = now - timedelta(minutes=110)
        session.end_time = now + timedelta(minutes=10)
        await db.commit()
    response = await client.post(problem + "/submissions", headers=admin_headers, json=body)
    record = response.json()["data"]["submission_id"]
    pending = await state(admin_headers, **light)
    assert pending["pending"] and not pending["records"] and not pending["rows"] and pending["me"] is None
    assert pending["detail"]["submissions_scope"] == "own"
    assert not (await state(user_headers, **light))["pending"]
    async with SessionLocal() as db:
        submission = await db.get(Submission, uuid_mod.UUID(record))
        submission.status = "accepted"
        submission.score = 100
        await db.commit()
    own = await state(admin_headers)
    assert own["board_mode"] == "room" and own["frozen"] and len(own["rows"]) == 2
    assert own["me"]["solved"] == 1 and own["records"][0]["id"] == record
    assert own["detail"]["problems"][0]["solved"]
    light_own = await state(admin_headers, **light)
    assert not light_own["pending"] and not light_own["records"] and not light_own["rows"]
    assert light_own["detail"]["problems"] == own["detail"]["problems"]
    records_only = await state(admin_headers, include_board="false")
    assert records_only["records"] == own["records"] and not records_only["rows"]
    board_only = await state(admin_headers, include_records="false")
    assert board_only["rows"] == own["rows"] and not board_only["records"]
    for mode in ("room", "history"):
        other = await state(user_headers, mode)
        assert not other["records"] and other["detail"]["problems"][0]["submission_count"] == 0
        assert len(other["rows"]) == 2 and all(not row["solved"] for row in other["rows"])
    assert (await client.get(f"{path}/submissions/{record}", headers=user_headers)).json()["code"] == 3001
    async with SessionLocal() as db:
        session = await db.get(VirtualSession, uuid_mod.UUID(sid))
        session.end_time = datetime.now(timezone.utc) - timedelta(microseconds=1)
        await db.commit()
    final = await state(user_headers)
    assert not final["frozen"] and final["rows"][0]["solved"] == 1
    assert final["detail"]["status"] == "finished"
    assert final["detail"]["submissions_scope"] == "all"
    assert final["records"] == own["records"]
    assert final["records"][0]["nickname"] == own["me"]["nickname"]
    assert (await state(user_headers, **light))["detail"]["problems"] == final["detail"]["problems"]
    shared = (await client.get(f"{path}/submissions/{record}", headers=user_headers)).json()
    assert shared["code"] == 0 and shared["data"]["code"] == body["code"]
    assert shared["data"]["user_id"] == own["me"]["user_id"]
    assert (await client.post(path + "/join", headers=admin_headers)).json()["code"] == 3002

    # A user allowed to view the original contest is still not a room participant.
    await register_user(client, "virtual-outsider@example.test", nickname="旁观者")
    outsider = {"Authorization": f"Bearer {await api_login(client, 'virtual-outsider@example.test', 'Pass@123')}"}
    outside = await state(outsider)
    assert outside["detail"]["submissions_scope"] == "denied" and not outside["records"]
    outside_history = (await client.get(history, headers=outsider)).json()["data"]
    assert outside_history["total"] == 0 and not outside_history["items"]
    assert (await client.get(f"{path}/submissions/{record}", headers=outsider)).json()["code"] == 3001
    assert (await client.post(path + "/join", headers=outsider)).json()["code"] == 3002

    # A completed room grants no permission over records in another room, even for the same original.
    other_session = (await create(start + timedelta(hours=4)))["data"]["id"]
    other_path = f"{root}/{other_session}"
    all_history = (await client.get(history, headers=user_headers)).json()["data"]
    counts = {item["id"]: item["registered_count"] for item in all_history["items"]}
    assert counts[sid] == 2 and counts[other_session] == 1
    assert (await client.get(f"{other_path}/submissions/{record}", headers=user_headers)).json()["code"] == 3001
    async with SessionLocal() as db:
        session = await db.get(VirtualSession, uuid_mod.UUID(other_session))
        session.start_time = now - timedelta(hours=4)
        session.end_time = now - timedelta(hours=2)
        await db.commit()
    assert (await client.get(f"{other_path}/submissions/{record}", headers=user_headers)).json()["code"] == 3001
    other_final = (await client.get(other_path, headers=user_headers)).json()["data"]
    assert other_final["detail"]["submissions_scope"] == "all" and not other_final["records"]
