"""团队模块集成测试（docs/contracts.md §6 / orgs.md）。

覆盖：组织内建团与角色授权、邀请链接生成 / 解析、加入申请与审批、
分配 / 取消管理员（仅创建者）、踢出 / 退出 / 解散的授权同步、非成员与普通成员的权限边界。
团队创建已收敛到组织端点 POST /orgs/{org_id}/teams（org_admin 门）。
"""
from __future__ import annotations

import uuid as uuid_mod

import httpx
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models.user import User, UserRole

from .conftest import api_login, create_org, register_user

TEAM_ADMIN_ROLE_ID = uuid_mod.UUID("55555555-5555-5555-5555-555555555555")


async def _org_admin_headers(client: httpx.AsyncClient, email: str = "mentor@pigeonoj.dev") -> tuple[dict[str, str], str]:
    """注册用户 → 站点 admin 创建组织并任命其为组织管理员 → (headers, org_id)。"""
    await register_user(client, email)
    token = await api_login(client, email, "Pass@123")
    headers = {"Authorization": f"Bearer {token}"}
    resp = await client.get("/api/v1/users/me", headers=headers)
    uid = resp.json()["data"]["id"]
    org_id = await create_org(client, f"组织-{email}", [uid])
    return headers, org_id


async def _create_team(
    client: httpx.AsyncClient, headers: dict[str, str], org_id: str, payload: dict
) -> dict:
    """组织内建团（org_admin 门），返回 TeamSummary。"""
    resp = await client.post(f"/api/v1/orgs/{org_id}/teams", json=payload, headers=headers)
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]


async def _extra_user_headers(client: httpx.AsyncClient, email: str) -> dict[str, str]:
    await register_user(client, email)
    token = await api_login(client, email, "Pass@123")
    return {"Authorization": f"Bearer {token}"}


async def _uid_of(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    """当前登录用户 id（GET /users/me）。"""
    resp = await client.get("/api/v1/users/me", headers=headers)
    assert resp.json()["code"] == 0, resp.text
    return resp.json()["data"]["id"]


async def test_create_team_and_permissions(client: httpx.AsyncClient) -> None:
    """组织内建团：org_admin 可建，普通用户 2003；创建者自动在册并成为 team_creator。"""
    mentor, org_id = await _org_admin_headers(client)
    team = await _create_team(client, mentor, org_id, {"name": "信奥集训队", "description": "校内集训"})
    team_id = team["id"]
    assert team["my_role"] == "creator"
    assert team["member_count"] == 1

    await _create_team(client, mentor, org_id, {"name": "算法二队"})

    resp = await client.get("/api/v1/teams/mine", headers=mentor)
    assert resp.json()["data"]["total"] == 2

    # 名称关键字过滤
    resp = await client.get(
        "/api/v1/teams/mine?keyword=%E4%BF%A1%E5%A5%A5", headers=mentor
    )
    assert resp.json()["data"]["total"] == 1
    assert resp.json()["data"]["items"][0]["id"] == team_id
    resp = await client.get("/api/v1/teams/mine?keyword=nomatch", headers=mentor)
    assert resp.json()["data"]["total"] == 0

    # 非组织成员不可在该组织建团；普通用户不可建团（全局 POST /teams 已移除 → 405）
    user = await _extra_user_headers(client, "creator2@pigeonoj.dev")
    resp = await client.post(f"/api/v1/orgs/{org_id}/teams", json={"name": "路人队"}, headers=user)
    assert resp.json()["code"] == 2003
    resp = await client.post("/api/v1/teams", json={"name": "路人队"}, headers=user)
    assert resp.status_code == 405

    # 非成员不可见详情
    resp = await client.get(f"/api/v1/teams/{team_id}", headers=user)
    assert resp.json()["code"] == 2003


async def test_invite_apply_review_flow(client: httpx.AsyncClient) -> None:
    """邀请 → 申请 → 审批闭环：通过后在册 + team_member 授权；重复申请 3003。"""
    mentor, org_id = await _org_admin_headers(client)
    avatar = "https://cdn.pigeonoj.dev/team/算法小组.png"
    team = await _create_team(client, mentor, org_id, {"name": "算法小组", "avatar_url": avatar})
    team_id = team["id"]

    # 生成邀请链接（public 解析）
    resp = await client.post(f"/api/v1/teams/{team_id}/invites", headers=mentor)
    assert resp.json()["code"] == 0, resp.text
    token = resp.json()["data"]["token"]
    assert resp.json()["data"]["expires_at"]

    resp = await client.get(f"/api/v1/teams/invites/{token}")
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["team_id"] == team_id
    assert resp.json()["data"]["team_name"] == "算法小组"
    # 解析响应携带团队头像（落地页渲染用），未设置时为 null
    assert resp.json()["data"]["avatar_url"] == avatar

    # 无效 token：解析与申请均 3001
    resp = await client.get("/api/v1/teams/invites/no-such-token")
    assert resp.json()["code"] == 3001
    user = await _extra_user_headers(client, "member1@pigeonoj.dev")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/applications",
        json={"invite_token": "bogus"},
        headers=user,
    )
    assert resp.json()["code"] == 3001

    # 提交申请（带有效 token）→ 重复申请 3003 → 审批通过
    resp = await client.post(
        f"/api/v1/teams/{team_id}/applications",
        json={"invite_token": token},
        headers=user,
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.post(
        f"/api/v1/teams/{team_id}/applications", json={"invite_token": token}, headers=user
    )
    assert resp.json()["code"] == 3003

    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=mentor)
    assert resp.json()["data"]["total"] == 1
    application = resp.json()["data"]["items"][0]
    assert application["status"] == "pending"
    assert application["invite_token"] == token

    resp = await client.post(
        f"/api/v1/teams/{team_id}/applications/{application['id']}/review",
        json={"approve": True},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text

    notices = (await client.get("/api/v1/inbox/system", headers=user)).json()["data"]["items"]
    assert len(notices) == 1 and notices[0]["kind"] == "team_join_approved"
    assert notices[0]["team_id"] == team_id and notices[0]["title"] == team["name"]

    # 通过后：成员可见详情与成员列表；成员列表含创建者与新人
    resp = await client.get(f"/api/v1/teams/{team_id}", headers=user)
    assert resp.json()["code"] == 0
    assert resp.json()["data"]["my_role"] == "member"
    assert resp.json()["data"]["member_count"] == 2
    resp = await client.get("/api/v1/teams/mine", headers=user)
    assert resp.json()["data"]["total"] == 1
    resp = await client.get(f"/api/v1/teams/{team_id}/members", headers=user)
    assert resp.json()["data"]["total"] == 2

    # 已在团队成员再申请 → 3003
    resp = await client.post(
        f"/api/v1/teams/{team_id}/applications", json={"invite_token": token}, headers=user
    )
    assert resp.json()["code"] == 3003


async def test_team_visibility_public_list_and_private_gate(
    client: httpx.AsyncClient,
) -> None:
    """团队可见性：公开团队进团队中心、可直接申请；私有团队不进公开列表、
    无邀请链接申请 403（凭链接放行）；mine=true 返回在册团队（公开 + 私有）；
    编辑可见性切换即时生效。"""
    mentor, org_id = await _org_admin_headers(client)

    # 创建公开团队 + 私有团队（默认 private）
    team = await _create_team(client, mentor, org_id, {"name": "公开集训队", "visibility": "public"})
    public_id = team["id"]
    assert team["visibility"] == "public"

    team = await _create_team(client, mentor, org_id, {"name": "神秘私队"})
    private_id = team["id"]
    assert team["visibility"] == "private"

    # 团队中心：匿名也可看，仅公开团队；my_role 为 None（非成员视图）
    resp = await client.get("/api/v1/teams")
    assert resp.json()["code"] == 0, resp.text
    items = {it["id"]: it for it in resp.json()["data"]["items"]}
    assert public_id in items
    assert private_id not in items
    assert items[public_id]["my_role"] is None

    # mine=true：匿名 401；登录后返回在册团队（公开 + 私有）
    resp = await client.get("/api/v1/teams?mine=true")
    assert resp.json()["code"] == 1001 or resp.status_code == 401
    resp = await client.get("/api/v1/teams?mine=true", headers=mentor)
    assert resp.json()["code"] == 0, resp.text
    mine_ids = {it["id"] for it in resp.json()["data"]["items"]}
    assert {public_id, private_id} <= mine_ids
    assert all(it["my_role"] == "creator" for it in resp.json()["data"]["items"])

    user = await _extra_user_headers(client, "visitor@pigeonoj.dev")

    # 公开团队：直接申请 → 成功；私有团队：无链接 403
    resp = await client.post(
        f"/api/v1/teams/{public_id}/applications", json={}, headers=user
    )
    assert resp.json()["code"] == 0, resp.text

    resp = await client.post(
        f"/api/v1/teams/{private_id}/applications", json={}, headers=user
    )
    assert resp.json()["code"] == 2003

    # 私有团队凭邀请链接申请 → 放行
    resp = await client.post(f"/api/v1/teams/{private_id}/invites", headers=mentor)
    invite_token = resp.json()["data"]["token"]
    resp = await client.post(
        f"/api/v1/teams/{private_id}/applications",
        json={"invite_token": invite_token},
        headers=user,
    )
    assert resp.json()["code"] == 0, resp.text

    # 审批两个申请 → user 在册两个团队
    for tid in (public_id, private_id):
        resp = await client.get(f"/api/v1/teams/{tid}/applications", headers=mentor)
        for application in resp.json()["data"]["items"]:
            if application["status"] != "pending":
                continue
            resp = await client.post(
                f"/api/v1/teams/{tid}/applications/{application['id']}/review",
                json={"approve": True},
                headers=mentor,
            )
            assert resp.json()["code"] == 0, resp.text
    resp = await client.get("/api/v1/teams?mine=true", headers=user)
    mine_ids = {it["id"] for it in resp.json()["data"]["items"]}
    assert {public_id, private_id} <= mine_ids

    # 公开列表的非成员视图与在册成员视图（user 现为公开团队成员，带角色）
    resp = await client.get("/api/v1/teams", headers=user)
    items = {it["id"]: it for it in resp.json()["data"]["items"]}
    assert items[public_id]["my_role"] == "member"

    # 编辑可见性：团队管理员把公开团队切私有 → 退出团队中心；再切回
    resp = await client.put(
        f"/api/v1/teams/{public_id}", json={"visibility": "private"}, headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["visibility"] == "private"
    resp = await client.get("/api/v1/teams")
    assert public_id not in {it["id"] for it in resp.json()["data"]["items"]}

    resp = await client.put(
        f"/api/v1/teams/{public_id}", json={"visibility": "public"}, headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get("/api/v1/teams")
    assert public_id in {it["id"] for it in resp.json()["data"]["items"]}


async def test_exit_then_public_list_role_not_stale(client: httpx.AsyncClient) -> None:
    """退出后公开列表 my_role 必须回落 None（回归）：
    成员判定以 team_members.active 为唯一口径，user_roles 角色残留（历史脏数据）
    不得让卡片显示「成员」并挡住重新申请。"""
    from app.enums import UserRoleScope

    from app.models.user import Role

    mentor, org_id = await _org_admin_headers(client)
    team = await _create_team(client, mentor, org_id, {"name": "复进队", "visibility": "public"})
    team_id = team["id"]
    user = await _extra_user_headers(client, "rejoiner@pigeonoj.dev")

    # 加入 → 审批 → 公开列表显示成员
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=user)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=mentor)
    application = next(a for a in resp.json()["data"]["items"] if a["status"] == "pending")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/applications/{application['id']}/review",
        json={"approve": True},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get("/api/v1/teams", headers=user)
    items = {it["id"]: it for it in resp.json()["data"]["items"]}
    assert items[team_id]["my_role"] == "member"

    # 退出 → 授权清理 → 公开列表回落非成员视图
    resp = await client.post(f"/api/v1/teams/{team_id}/exit", headers=user)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get("/api/v1/teams", headers=user)
    items = {it["id"]: it for it in resp.json()["data"]["items"]}
    assert items[team_id]["my_role"] is None

    # 模拟历史脏数据：手动回插一条 team 作用域角色行（旧版本退出未清理的形态）
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "rejoiner@pigeonoj.dev"))).scalar_one().id
        role_id = (
            await db.execute(select(Role.id).where(Role.code == "team_member"))
        ).scalar_one()
        db.add(UserRole(user_id=uid, role_id=role_id, scope=UserRoleScope.TEAM, object_id=uuid_mod.UUID(team_id)))
        await db.commit()

    # 脏角色不得让卡片显示「成员」；详情仍 2003；重新申请入口保持可用
    resp = await client.get("/api/v1/teams", headers=user)
    items = {it["id"]: it for it in resp.json()["data"]["items"]}
    assert items[team_id]["my_role"] is None
    resp = await client.get(f"/api/v1/teams/{team_id}", headers=user)
    assert resp.json()["code"] == 2003

    for section in ("problems", "problem-sets", "contests", "homeworks"):
        response = await client.get(f"/api/v1/teams/{team_id}/{section}", headers=user)
        assert response.json()["code"] == 2003, response.text

    # 重新申请 → 审批 → 恢复成员
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={}, headers=user)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=mentor)
    application = next(a for a in resp.json()["data"]["items"] if a["status"] == "pending")
    resp = await client.post(
        f"/api/v1/teams/{team_id}/applications/{application['id']}/review",
        json={"approve": True},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get("/api/v1/teams", headers=user)
    items = {it["id"]: it for it in resp.json()["data"]["items"]}
    assert items[team_id]["my_role"] == "member"


async def test_admin_assignment(client: httpx.AsyncClient) -> None:
    """分配 / 取消管理员：仅创建者；分配后可执行团队管理操作；取消后权限回收。"""
    mentor, org_id = await _org_admin_headers(client)
    team = await _create_team(client, mentor, org_id, {"name": "管理分配队"})
    team_id = team["id"]
    user = await _extra_user_headers(client, "admin2@pigeonoj.dev")

    resp = await client.post(f"/api/v1/teams/{team_id}/invites", headers=mentor)
    token = resp.json()["data"]["token"]
    resp = await client.post(f"/api/v1/teams/{team_id}/applications", json={"invite_token": token}, headers=user)
    assert resp.json()["code"] == 0
    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=mentor)
    application = resp.json()["data"]["items"][0]
    resp = await client.post(
        f"/api/v1/teams/{team_id}/applications/{application['id']}/review",
        json={"approve": True},
        headers=mentor,
    )
    assert resp.json()["code"] == 0

    uid = await client.get(f"/api/v1/teams/{team_id}/members", headers=mentor)
    members = uid.json()["data"]["items"]
    target_uid = next(m["user_id"] for m in members if not m["is_creator"])

    # 非创建者不可分配管理员
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{target_uid}/admin",
        json={"is_admin": True},
        headers=user,
    )
    assert resp.json()["code"] == 2003

    # 分配管理员：成员可见 is_admin 标记，可生成邀请 / 查看申请列表
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{target_uid}/admin",
        json={"is_admin": True},
        headers=mentor,
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.post(f"/api/v1/teams/{team_id}/invites", headers=user)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=user)
    assert resp.json()["code"] == 0
    resp = await client.get(f"/api/v1/teams/{team_id}/members", headers=user)
    assert next(m["is_admin"] for m in resp.json()["data"]["items"] if m["user_id"] == target_uid)

    # 取消管理员：管理权限回收
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{target_uid}/admin",
        json={"is_admin": False},
        headers=mentor,
    )
    assert resp.json()["code"] == 0
    resp = await client.post(f"/api/v1/teams/{team_id}/invites", headers=user)
    assert resp.json()["code"] == 2003

    # 普通成员不可查看申请列表
    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=user)
    assert resp.json()["code"] == 2003

    # 目标非在册成员 → 3001；创建者本身不可被分配 → 2003
    creator_id = next(m["user_id"] for m in members if m["is_creator"])
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{uuid_mod.uuid4()}/admin",
        json={"is_admin": True},
        headers=mentor,
    )
    assert resp.json()["code"] == 3001
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{creator_id}/admin",
        json={"is_admin": True},
        headers=mentor,
    )
    assert resp.json()["code"] == 2003


async def test_kick_exit_disband(client: httpx.AsyncClient) -> None:
    """踢出 / 退出 / 解散：成员状态与团队授权同步清理；解散仅创建者。"""
    mentor, org_id = await _org_admin_headers(client)
    team = await _create_team(client, mentor, org_id, {"name": "生命周期队"})
    team_id = team["id"]

    member_a = await _extra_user_headers(client, "kickme@pigeonoj.dev")
    member_b = await _extra_user_headers(client, "exitme@pigeonoj.dev")
    admin2 = await _extra_user_headers(client, "disbander@pigeonoj.dev")
    for headers in (member_a, member_b):
        resp = await client.post(f"/api/v1/teams/{team_id}/invites", headers=mentor)
        invite_token = resp.json()["data"]["token"]
        resp = await client.post(
            f"/api/v1/teams/{team_id}/applications",
            json={"invite_token": invite_token},
            headers=headers,
        )
        assert resp.json()["code"] == 0
    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=mentor)
    for application in resp.json()["data"]["items"]:
        resp = await client.post(
            f"/api/v1/teams/{team_id}/applications/{application['id']}/review",
            json={"approve": True},
            headers=mentor,
        )
        assert resp.json()["code"] == 0

    # 提升一人为管理员（后续用于验证非创建者不可解散）
    resp = await client.get(f"/api/v1/teams/{team_id}/members", headers=mentor)
    members = resp.json()["data"]["items"]
    admin_uid = next(m["user_id"] for m in members if not m["is_creator"])
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{admin_uid}/admin",
        json={"is_admin": True},
        headers=mentor,
    )
    assert resp.json()["code"] == 0

    # 管理员不可移除自己（应走 exit 通道，kicked 语义不适用于主动退出）
    resp = await client.delete(
        f"/api/v1/teams/{team_id}/members/{admin_uid}", headers=member_a
    )
    assert resp.json()["code"] == 2003

    # 踢出 member_a：授权清理（我的团队为空、不可见详情）；创建者不可被踢
    resp = await client.delete(
        f"/api/v1/teams/{team_id}/members/{await _uid_of(client, member_a)}", headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get("/api/v1/teams/mine", headers=member_a)
    assert resp.json()["data"]["total"] == 0
    resp = await client.get(f"/api/v1/teams/{team_id}", headers=member_a)
    assert resp.json()["code"] == 2003

    creator_uid = next(m["user_id"] for m in members if m["is_creator"])
    resp = await client.delete(f"/api/v1/teams/{team_id}/members/{creator_uid}", headers=mentor)
    assert resp.json()["code"] == 2003

    # 退出：创建者不可退出；成员退出后授权清理
    resp = await client.post(f"/api/v1/teams/{team_id}/exit", headers=mentor)
    assert resp.json()["code"] == 2003
    resp = await client.post(f"/api/v1/teams/{team_id}/exit", headers=admin2)
    assert resp.json()["code"] == 2003  # 非成员
    resp = await client.post(f"/api/v1/teams/{team_id}/exit", headers=member_b)
    assert resp.json()["code"] == 0
    resp = await client.get(f"/api/v1/teams/{team_id}/members", headers=mentor)
    assert resp.json()["data"]["total"] == 1  # 仅剩创建者

    # 解散：非创建者（即便管理员）2003；创建者可解散；解散后授权全清
    resp = await client.delete(f"/api/v1/teams/{team_id}", headers=member_b)
    assert resp.json()["code"] == 2003
    resp = await client.delete(f"/api/v1/teams/{team_id}", headers=mentor)
    assert resp.json()["code"] == 0, resp.text

    resp = await client.get(f"/api/v1/teams/{team_id}", headers=mentor)
    assert resp.json()["code"] == 2003  # 已解散：成员授权清理，不可见详情
    resp = await client.get("/api/v1/teams/mine", headers=mentor)
    assert resp.json()["data"]["total"] == 0
    resp = await client.delete(f"/api/v1/teams/{team_id}", headers=mentor)
    assert resp.json()["code"] in (2003, 3002)  # 幂等：再次解散拒绝（3002=团队已解散）


async def test_admin_disband_escape_hatch(client: httpx.AsyncClient) -> None:
    """站点 admin 代解散（治理逃生门）：创建者缺失时无人能解散团队，admin 可兜底；
    解散后授权与在册状态清理。"""
    from .conftest import admin_api_headers

    mentor, org_id = await _org_admin_headers(client)
    team = await _create_team(client, mentor, org_id, {"name": "逃生门队"})
    team_id = team["id"]
    member = await _extra_user_headers(client, "hatch@pigeonoj.dev")
    resp = await client.post(f"/api/v1/teams/{team_id}/invites", headers=mentor)
    token = resp.json()["data"]["token"]
    resp = await client.post(
        f"/api/v1/teams/{team_id}/applications", json={"invite_token": token}, headers=member
    )
    assert resp.json()["code"] == 0
    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=mentor)
    application = resp.json()["data"]["items"][0]
    resp = await client.post(
        f"/api/v1/teams/{team_id}/applications/{application['id']}/review",
        json={"approve": True},
        headers=mentor,
    )
    assert resp.json()["code"] == 0

    admin = await admin_api_headers(client)
    # 非站点 admin 不可代解散
    resp = await client.post(f"/api/v1/admin/teams/{team_id}/disband", headers=member)
    assert resp.json()["code"] == 2003
    resp = await client.delete(f"/api/v1/teams/{team_id}", headers=member)
    assert resp.json()["code"] == 2003

    # admin 代解散 → 在册成员授权清理、团队不可见
    resp = await client.post(f"/api/v1/admin/teams/{team_id}/disband", headers=admin)
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(f"/api/v1/teams/{team_id}", headers=mentor)
    assert resp.json()["code"] == 2003
    resp = await client.get("/api/v1/teams/mine", headers=member)
    assert resp.json()["data"]["total"] == 0
    # 幂等：再次代解散拒绝
    resp = await client.post(f"/api/v1/admin/teams/{team_id}/disband", headers=admin)
    assert resp.json()["code"] in (2003, 409, 3002)


async def test_member_note(client: httpx.AsyncClient) -> None:
    """成员备注：本人自备注；创建者备注他人；普通成员不可备注他人（2003）；空串清除；超长 1001。"""
    mentor, org_id = await _org_admin_headers(client)
    team = await _create_team(client, mentor, org_id, {"name": "备注队"})
    team_id = team["id"]

    member = await _extra_user_headers(client, "noteme@pigeonoj.dev")
    other = await _extra_user_headers(client, "notetarget@pigeonoj.dev")
    for headers in (member, other):
        resp = await client.post(f"/api/v1/teams/{team_id}/invites", headers=mentor)
        invite_token = resp.json()["data"]["token"]
        resp = await client.post(
            f"/api/v1/teams/{team_id}/applications",
            json={"invite_token": invite_token},
            headers=headers,
        )
        assert resp.json()["code"] == 0
    resp = await client.get(f"/api/v1/teams/{team_id}/applications", headers=mentor)
    for application in resp.json()["data"]["items"]:
        resp = await client.post(
            f"/api/v1/teams/{team_id}/applications/{application['id']}/review",
            json={"approve": True},
            headers=mentor,
        )
        assert resp.json()["code"] == 0

    member_uid = await _uid_of(client, member)
    other_uid = await _uid_of(client, other)

    # 本人自备注；创建者备注他人，成员列表回带 note
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{member_uid}/note", json={"note": "我是备注"}, headers=member
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{other_uid}/note", json={"note": "目标备注"}, headers=mentor
    )
    assert resp.json()["code"] == 0, resp.text
    resp = await client.get(f"/api/v1/teams/{team_id}/members", headers=mentor)
    notes = {m["user_id"]: m["note"] for m in resp.json()["data"]["items"]}
    assert notes[member_uid] == "我是备注"
    assert notes[other_uid] == "目标备注"

    # 普通成员不可备注他人
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{other_uid}/note", json={"note": "越权"}, headers=member
    )
    assert resp.json()["code"] == 2003

    # 空白串视为清除
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{member_uid}/note", json={"note": "  "}, headers=member
    )
    assert resp.json()["code"] == 0
    resp = await client.get(f"/api/v1/teams/{team_id}/members", headers=member)
    notes = {m["user_id"]: m["note"] for m in resp.json()["data"]["items"]}
    assert notes[member_uid] is None

    # 超长（>64）→ 参数校验统一信封 1001
    resp = await client.put(
        f"/api/v1/teams/{team_id}/members/{member_uid}/note",
        json={"note": "长" * 65},
        headers=member,
    )
    assert resp.json()["code"] == 1001


async def test_rejection_notifies_applicant_only(client, user_headers):
    mentor, org_id = await _org_admin_headers(client)
    team = await _create_team(client, mentor, org_id, {"name": "训练小组", "visibility": "public"})
    path = f"/api/v1/teams/{team['id']}/applications"
    assert (await client.post(path, headers=user_headers, json={})).json()["code"] == 0
    application = (await client.get(path, headers=mentor)).json()["data"]["items"][0]
    for code in (0, 3002):
        resp = await client.post(f"{path}/{application['id']}/review", headers=mentor, json={"approve": False})
        assert resp.json()["code"] == code
    data = (await client.get("/api/v1/inbox/system", headers=user_headers)).json()["data"]
    assert data["total"] == 1
    notice = data["items"][0]
    assert notice["kind"] == "team_join_rejected" and notice["team_id"] is None
    mentor_notices = (await client.get("/api/v1/inbox/system", headers=mentor)).json()["data"]["items"]
    assert [n["kind"] for n in mentor_notices] == ["team_join_requested"]


async def test_join_application_reminders_are_scoped_and_independent_of_read_state(client: httpx.AsyncClient):
    mentor, org_id = await _org_admin_headers(client)
    team = await _create_team(client, mentor, org_id, {"name": "通知测试队", "visibility": "public"})
    tid = team["id"]
    admin = await _extra_user_headers(client, "reminder-admin@pigeonoj.dev")
    member = await _extra_user_headers(client, "reminder-member@pigeonoj.dev")
    applicant = await _extra_user_headers(client, "reminder-applicant@pigeonoj.dev")
    url = f"/api/v1/teams/{tid}/applications"

    async def submit(headers, payload=None):
        result = await client.post(url, headers=headers, json=payload or {})
        assert result.json()["code"] == 0, result.text

    async def pending(headers):
        response = await client.get(url, headers=headers)
        return response.json()["data"]["items"]

    async def decide(headers, item, approve):
        result = await client.post(f"{url}/{item['id']}/review", headers=headers, json={"approve": approve})
        assert result.json()["code"] == 0, result.text

    async def notices(headers):
        response = await client.get("/api/v1/inbox/system", headers=headers)
        return response.json()["data"]["items"]

    async def count(headers):
        response = await client.get(f"/api/v1/teams/{tid}", headers=headers)
        return response.json()["data"]["pending_application_count"]

    for new_member in (admin, member):
        await submit(new_member)
        await decide(mentor, (await pending(mentor))[0], True)

    admin_id = await _uid_of(client, admin)
    # Match the production authorization path via the public team API.
    response = await client.put(f"/api/v1/teams/{tid}/members/{admin_id}/admin", headers=mentor, json={"is_admin": True})
    assert response.json()["code"] == 0, response.text

    before = len(await notices(mentor))
    response = await client.post(f"/api/v1/teams/{tid}/invites", headers=mentor)
    token = response.json()["data"]["token"]
    await submit(applicant, {"invite_token": token})
    response = await client.post(url, headers=applicant, json={"invite_token": token})
    assert response.json()["code"] == 3003

    creator_notices = await notices(mentor)
    assert len(creator_notices) == before + 1
    requested = creator_notices[0]
    assert requested["kind"] == "team_join_requested"
    assert requested["team_id"] == tid
    assert requested["read_at"] is None
    assert (await notices(admin))[0]["id"] == requested["id"]
    assert not any(n["kind"] == "team_join_requested" for n in await notices(member))
    assert await notices(applicant) == []
    assert await count(mentor) == await count(admin) == 1
    assert await count(member) == 0
    for headers, expected in ((mentor, 1), (admin, 1), (member, 0), (applicant, 0), ({}, 0)):
        result = await client.get("/api/v1/teams", headers=headers)
        row = next(row for row in result.json()["data"]["items"] if row["id"] == tid)
        assert row["pending_application_count"] == expected
    result = await client.get("/api/v1/teams/mine", headers=admin)
    assert result.json()["data"]["items"][0]["pending_application_count"] == 1

    result = await client.post(f"/api/v1/inbox/system/read?nid={requested['id']}", headers=mentor)
    assert result.json()["code"] == 0
    assert (await notices(mentor))[0]["read_at"] is not None
    assert (await notices(admin))[0]["read_at"] is None
    assert await count(mentor) == 1
    await decide(admin, (await pending(admin))[0], False)
    assert await count(mentor) == await count(admin) == 0
    assert (await notices(applicant))[0]["kind"] == "team_join_rejected"

    # A new direct application is a new event; revocation suppresses admin link and count.
    await submit(applicant)
    response = await client.put(f"/api/v1/teams/{tid}/members/{admin_id}/admin", headers=mentor, json={"is_admin": False})
    assert response.json()["code"] == 0, response.text
    assert await count(admin) == 0
    assert all(n["team_id"] is None for n in await notices(admin) if n["kind"] == "team_join_requested")
    await decide(mentor, (await pending(mentor))[0], True)
    assert await count(mentor) == 0
