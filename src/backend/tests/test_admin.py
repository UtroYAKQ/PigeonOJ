"""管理 / 运维模块集成测试（docs/contracts.md §12）：权限 / 用户管理 / 配置 / 日志 / 举报。"""
from __future__ import annotations


import uuid
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.models.user import User, UserSession
from app.core.database import SessionLocal
from app.core.dependency import REQUEST_STATE_USER_ID
from app.core.middlewares import (
    AuditLogWriter,
    ExceptionLogRecord,
    RequestLogRecord,
    RequestLoggingMiddleware,
    audit_log_writer,
    flush_audit_logs,
)
from app.models.system_config import SystemConfig

from .conftest import api_login, register_user

PASSWORD = "Pass@123"


@pytest.fixture(autouse=True)
async def _drain_audit_logs():
    """日志异步入队：每例前后显式 flush，避免跨用例残留与依赖 sleep。"""
    await flush_audit_logs()
    yield
    await flush_audit_logs()


async def test_admin_requires_admin_role(client: httpx.AsyncClient, user_headers: dict[str, str]) -> None:
    resp = await client.get("/api/v1/admin/users", headers=user_headers)
    assert resp.json()["code"] == 2003
    resp = await client.get("/api/v1/admin/users")
    assert resp.json()["code"] == 2001



async def test_admin_list_users(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    resp = await client.get("/api/v1/admin/users?page=1&page_size=5", headers=admin_headers)
    assert resp.json()["code"] == 0
    data = resp.json()["data"]
    assert data["page"] == 1
    assert data["page_size"] == 5
    assert data["total"] >= 2
    assert "password" not in data["items"][0]

    resp = await client.get("/api/v1/admin/users?keyword=admin", headers=admin_headers)
    items = resp.json()["data"]["items"]
    assert items and all("admin" in u["email"] or "admin" in u["nickname"] for u in items)


async def test_admin_lookup_user_by_email(
    client: httpx.AsyncClient, admin_headers: dict[str, str]
) -> None:
    """按邮箱精确查找用户：大小写不敏感、仅 active、非法邮箱 1001。"""
    resp = await client.get(
        "/api/v1/admin/users/lookup",
        params={"email": "User@pigeonoj.dev"},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0
    items = resp.json()["data"]
    assert len(items) == 1
    assert items[0]["email"] == "user@pigeonoj.dev"
    assert items[0]["nickname"] == "普通用户"

    resp = await client.get(
        "/api/v1/admin/users/lookup",
        params={"email": "nobody@pigeonoj.dev"},
        headers=admin_headers,
    )
    assert resp.json()["data"] == []

    resp = await client.get(
        "/api/v1/admin/users/lookup",
        params={"email": "not-an-email"},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 1001


async def test_admin_lookup_requires_admin(
    client: httpx.AsyncClient, user_headers: dict[str, str]
) -> None:
    resp = await client.get(
        "/api/v1/admin/users/lookup",
        params={"email": "user@pigeonoj.dev"},
        headers=user_headers,
    )
    assert resp.json()["code"] == 2003


async def test_admin_set_roles(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    await register_user(client, "roles@pigeonoj.dev")
    users = (await client.get("/api/v1/admin/users?keyword=roles@pigeonoj.dev", headers=admin_headers)).json()["data"]["items"]
    uid = users[0]["id"]
    # 单一角色模型：整体替换为指定角色（tutor 已下线，合法全局角色 = admin / user）
    resp = await client.put(f"/api/v1/admin/users/{uid}/roles", json={"role_id": "admin"}, headers=admin_headers)
    assert resp.json()["code"] == 0
    token = await api_login(client, "roles@pigeonoj.dev", PASSWORD)
    me = (await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})).json()["data"]
    assert me["roles"] == ["admin"]
    # 换角色 → 整体替换，不叠加
    resp = await client.put(f"/api/v1/admin/users/{uid}/roles", json={"role_id": "user"}, headers=admin_headers)
    assert resp.json()["code"] == 0
    me = (await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})).json()["data"]
    assert me["roles"] == ["user"]
    for code in ("team_admin", "org_member"):
        resp = await client.put(f"/api/v1/admin/users/{uid}/roles", json={"role_id": code}, headers=admin_headers)
        assert resp.json()["code"] == 1001
    # 非法角色 → 1001
    resp = await client.put(f"/api/v1/admin/users/{uid}/roles", json={"role_id": "superman"}, headers=admin_headers)
    assert resp.json()["code"] == 1001
    # 缺字段 → 1001
    resp = await client.put(f"/api/v1/admin/users/{uid}/roles", json={}, headers=admin_headers)
    assert resp.json()["code"] == 1001


async def test_admin_ban_freeze_flow(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    await register_user(client, "ban@pigeonoj.dev")
    users = (await client.get("/api/v1/admin/users?keyword=ban@pigeonoj.dev", headers=admin_headers)).json()["data"]["items"]
    uid = users[0]["id"]

    # 冻结 = 短时封禁：落库 frozen + frozen_until（缺省 15 分钟），期内登录 3002
    resp = await client.post(
        f"/api/v1/admin/users/{uid}/freeze", json={"reason": "测试冻结"}, headers=admin_headers
    )
    assert resp.json()["code"] == 0
    async with SessionLocal() as db:
        row = (await db.execute(select(User).where(User.email == "ban@pigeonoj.dev"))).scalar_one()
        assert row.status == "frozen"
        assert row.frozen_until is not None
    resp = await client.post("/api/v1/auth/login", json={"email": "ban@pigeonoj.dev", "password": PASSWORD})
    assert resp.json()["code"] == 3002
    await client.post(f"/api/v1/admin/users/{uid}/unfreeze", headers=admin_headers)
    async with SessionLocal() as db:
        row = (await db.execute(select(User).where(User.email == "ban@pigeonoj.dev"))).scalar_one()
        assert row.status == "active"
        assert row.frozen_until is None

    resp = await client.post(f"/api/v1/admin/users/{uid}/ban", json={"reason": "违规"}, headers=admin_headers)
    assert resp.json()["code"] == 0
    resp = await client.post("/api/v1/auth/login", json={"email": "ban@pigeonoj.dev", "password": PASSWORD})
    assert resp.json()["code"] == 3002
    resp = await client.post(f"/api/v1/admin/users/{uid}/unban", headers=admin_headers)
    assert resp.json()["code"] == 0
    resp = await client.post("/api/v1/auth/login", json={"email": "ban@pigeonoj.dev", "password": PASSWORD})
    assert resp.json()["code"] == 0


async def test_admin_online_users(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    """在线用户面板：窗口内有活跃回写的会话按活跃倒序展示；非在线用户不出现。"""
    await register_user(client, "surfer@pigeonoj.dev")
    # 登录即创建会话（last_active_at = 登录时刻），再发一次认证请求驱动活跃回写
    token = await api_login(client, "surfer@pigeonoj.dev", PASSWORD)
    resp = await client.get(
        "/api/v1/users/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.json()["code"] == 0

    resp = await client.get("/api/v1/admin/users/online", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    data = resp.json()["data"]
    assert data["total"] >= 1
    emails = [it["email"] for it in data["items"]]
    assert "surfer@pigeonoj.dev" in emails
    assert "admin@pigeonoj.dev" in emails  # 发起本次请求的 admin 自身必然在线

    # 条目字段完整性（最近活跃倒序）
    first = data["items"][0]
    for field in ("user_id", "nickname", "email", "role", "status", "last_active_at"):
        assert field in first
    times = [it["last_active_at"] for it in data["items"]]
    assert times == sorted(times, reverse=True)

    # keyword 按昵称 / 邮箱模糊过滤
    resp = await client.get(
        "/api/v1/admin/users/online", params={"keyword": "surfer"}, headers=admin_headers
    )
    assert resp.json()["code"] == 0, resp.text
    filtered = resp.json()["data"]
    assert [it["email"] for it in filtered["items"]] == ["surfer@pigeonoj.dev"]
    assert filtered["total"] == 1

    # 非管理员访问 → 2003
    user_headers = {"Authorization": f"Bearer {token}"}
    resp = await client.get("/api/v1/admin/users/online", headers=user_headers)
    assert resp.json()["code"] == 2003


async def test_admin_online_users_dedup_per_device(
    client: httpx.AsyncClient, admin_headers: dict[str, str]
) -> None:
    """在线面板同设备去重：同 user + 同 device 多会话只展示最近活跃一行（登录竞态残留收敛）；
    UA 无法识别（device_info=NULL）不参与去重，各自成行。"""
    await register_user(client, "ghost@pigeonoj.dev")
    async with SessionLocal() as db:
        row = (
            await db.execute(select(User).where(User.email == "ghost@pigeonoj.dev"))
        ).scalar_one()
        now = datetime.now()
        late = now - timedelta(seconds=10)
        early = now - timedelta(seconds=60)
        db.add_all(
            [
                # 同设备（Chrome · Windows）双会话：模拟并发登录竞态残留
                UserSession(
                    user_id=row.id, token="b" * 64, device_info="Chrome · Windows",
                    expires_at=now + timedelta(days=1), last_active_at=early,
                ),
                UserSession(
                    user_id=row.id, token="c" * 64, device_info="Chrome · Windows",
                    expires_at=now + timedelta(days=1), last_active_at=late,
                ),
                # UA 无法识别（NULL 设备）：各自成行
                UserSession(
                    user_id=row.id, token="d" * 64, device_info=None,
                    expires_at=now + timedelta(days=1), last_active_at=now - timedelta(seconds=50),
                ),
                UserSession(
                    user_id=row.id, token="e" * 64, device_info=None,
                    expires_at=now + timedelta(days=1), last_active_at=now - timedelta(seconds=20),
                ),
            ]
        )
        await db.commit()

    resp = await client.get("/api/v1/admin/users/online", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    items = [it for it in resp.json()["data"]["items"] if it["email"] == "ghost@pigeonoj.dev"]
    assert len(items) == 3  # 同设备 2 → 1 + NULL 设备 2
    device_rows = [it for it in items if it["device_info"] == "Chrome · Windows"]
    assert len(device_rows) == 1
    # 保留的是最近活跃（-10s）那条：晚于 NULL 设备中较新的 -20s 行
    null_rows = [it for it in items if it["device_info"] is None]
    assert device_rows[0]["last_active_at"] > max(it["last_active_at"] for it in null_rows)


async def test_admin_configs(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    resp = await client.get("/api/v1/admin/configs", headers=admin_headers)
    assert resp.json()["code"] == 0
    configs = resp.json()["data"]
    assert any(c["config_key"] == "site.name" for c in configs)

    resp = await client.get("/api/v1/admin/configs?category=site", headers=admin_headers)
    assert all(c["category"] == "site" for c in resp.json()["data"])

    target = next(c for c in configs if c["config_key"] == "site.name")
    resp = await client.put(
        "/api/v1/admin/configs", json={"items": [{"id": target["id"], "config_value": "PigeonOJ 测试"}]}, headers=admin_headers
    )
    assert resp.json()["code"] == 0
    after = (await client.get("/api/v1/admin/configs?category=site", headers=admin_headers)).json()["data"]
    updated = next(c for c in after if c["config_key"] == "site.name")
    assert updated["config_value"] == "PigeonOJ 测试"
    assert updated["updated_by"] == "管理员"


async def test_site_config_public(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    """公开站点配置：未登录可读，仅暴露白名单字段，且随管理端修改实时生效。"""
    resp = await client.get("/api/v1/site-config")
    assert resp.json()["code"] == 0
    data = resp.json()["data"]
    assert set(data) == {
        "name", "logo", "icp", "default_theme",
        "register_enabled", "email_verify_enabled",
        "banners", "announcement",
    }
    assert data["banners"] == [] and data["announcement"] == ""
    assert data["register_enabled"] is True
    assert data["email_verify_enabled"] is True

    configs = (await client.get("/api/v1/admin/configs?category=site", headers=admin_headers)).json()["data"]
    name_row = next(c for c in configs if c["config_key"] == "site.name")
    reg_row = next(c for c in configs if c["config_key"] == "site.register_enabled")
    await client.put(
        "/api/v1/admin/configs",
        json={"items": [
            {"id": name_row["id"], "config_value": "鸽子 OJ"},
            {"id": reg_row["id"], "config_value": False},
        ]},
        headers=admin_headers,
    )
    after = (await client.get("/api/v1/site-config")).json()["data"]
    assert after["name"] == "鸽子 OJ"
    assert after["register_enabled"] is False


async def test_admin_smtp_password_masked(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    """敏感配置（*.password）：列表掩码返回；提交掩码值视为未修改，提交新值才落库。"""
    configs = (await client.get("/api/v1/admin/configs?category=auth_email", headers=admin_headers)).json()["data"]
    pwd = next(c for c in configs if c["config_key"] == "email.smtp.password")
    await client.put(
        "/api/v1/admin/configs",
        json={"items": [{"id": pwd["id"], "config_value": "smtp-secret-1"}]},
        headers=admin_headers,
    )

    async def db_value() -> str:
        async with SessionLocal() as db:
            row = (
                await db.execute(
                    select(SystemConfig).where(SystemConfig.config_key == "email.smtp.password")
                )
            ).scalar_one()
            return row.config_value

    assert await db_value() == "smtp-secret-1"
    # 掩码回写 → 保持原值
    await client.put(
        "/api/v1/admin/configs",
        json={"items": [{"id": pwd["id"], "config_value": "******"}]},
        headers=admin_headers,
    )
    assert await db_value() == "smtp-secret-1"
    # 新值 → 落库；列表仍掩码显示
    listed = (
        await client.put(
            "/api/v1/admin/configs",
            json={"items": [{"id": pwd["id"], "config_value": "smtp-secret-2"}]},
            headers=admin_headers,
        )
    ).json()["data"]
    assert await db_value() == "smtp-secret-2"
    assert next(c for c in listed if c["config_key"] == "email.smtp.password")["config_value"] == "******"


async def test_admin_logs(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    # 触发一些请求/登录日志
    await client.get("/api/v1/admin/configs", headers=admin_headers)
    await api_login(client, "user@pigeonoj.dev", "User@123")
    await flush_audit_logs()
    for log_type in ("request", "login", "exception"):
        resp = await client.get(f"/api/v1/admin/logs/{log_type}", headers=admin_headers)
        assert resp.json()["code"] == 0
        assert isinstance(resp.json()["data"]["items"], list)
    resp = await client.get("/api/v1/admin/logs/unknown", headers=admin_headers)
    assert resp.json()["code"] == 3001


async def test_admin_logs_nickname_filter(
    client: httpx.AsyncClient, admin_headers: dict[str, str]
) -> None:
    """nickname 参数按 users.nickname 模糊过滤三类日志；与 keyword 叠加生效。"""
    from app.models.audit import LoginLog, RequestLog

    marker = uuid.uuid4().hex[:12]
    # 匿名请求日志行（user_id 为空，nickname 过滤应排除）
    async with SessionLocal() as db:
        db.add(RequestLog(request_id=f"anon-{marker}", method="GET",
                          path=f"/anon/{marker}", status_code=200, created_at=datetime.now()))
        db.add(LoginLog(email=f"anon-{marker}@t.local", action="login", success=False,
                        reason="anon", created_at=datetime.now()))
        await db.commit()

    # 管理员（昵称「管理员」）触发认证请求日志 → user_id 落库
    await client.get(f"/api/v1/admin/configs?probe={marker}", headers=admin_headers)
    await flush_audit_logs()

    # 昵称模糊命中：返回行全部带该昵称
    for log_type in ("request", "login"):
        resp = await client.get(
            f"/api/v1/admin/logs/{log_type}?nickname=管理", headers=admin_headers
        )
        body = resp.json()
        assert body["code"] == 0, body
        items = body["data"]["items"]
        assert items, f"{log_type} 应能按昵称查到日志"
        assert all(item["nickname"] == "管理员" for item in items)

    # 匿名行被昵称过滤排除（不带 user_id 的行不命中）
    resp = await client.get(
        f"/api/v1/admin/logs/request?nickname=管理&keyword=anon-{marker}", headers=admin_headers
    )
    assert resp.json()["data"]["total"] == 0

    # 无命中昵称 → 空结果
    resp = await client.get(
        f"/api/v1/admin/logs/request?nickname=no-such-user-{marker}", headers=admin_headers
    )
    assert resp.json()["data"]["total"] == 0


async def test_admin_clear_logs(
    client: httpx.AsyncClient, admin_headers: dict[str, str], user_headers: dict[str, str]
) -> None:
    """一键清空：旧行删除；非 admin 403；非法类型 3001。

    注意：GET 查询自身的请求也会被中间件记录，因此用清空前种下的唯一标记行
    断言「旧行已删」，而非断言 total == 0。
    """
    from app.models.audit import ExceptionLog, LoginLog, RequestLog

    marker = uuid.uuid4().hex[:12]
    async with SessionLocal() as db:
        db.add(RequestLog(request_id=f"clr-{marker}", method="GET", path=f"/clr/{marker}",
                          status_code=200, created_at=datetime.now()))
        db.add(LoginLog(email=f"clr-{marker}@t.local", action="login", success=False,
                        reason="clr", created_at=datetime.now()))
        db.add(ExceptionLog(level="error", message=f"clr-{marker}", created_at=datetime.now()))
        await db.commit()

    # 非 admin → 403
    r = await client.delete("/api/v1/admin/logs/request", headers=user_headers)
    assert r.status_code == 403, r.text

    # 非法类型 → 3001
    r = await client.delete("/api/v1/admin/logs/unknown", headers=admin_headers)
    assert r.json()["code"] == 3001

    # 清空：标记行消失（查询自身的日志行除外，不算失败）
    for log_type in ("request", "login", "exception"):
        r = await client.delete(f"/api/v1/admin/logs/{log_type}", headers=admin_headers)
        assert r.json()["code"] == 0, r.text
        after = (
            await client.get(
                f"/api/v1/admin/logs/{log_type}?keyword=clr-{marker}", headers=admin_headers
            )
        ).json()
        assert after["data"]["total"] == 0
        assert after["data"]["items"] == []


async def test_request_log_records_forwarded_ip_and_request_id(
    client: httpx.AsyncClient, admin_headers: dict[str, str]
) -> None:
    """经代理请求：XFF 公网段落库为 ip_address，响应头回传 X-Request-Id；
    认证请求（GET /users/me）的 user_id / nickname 落库关联。"""
    request_id = None
    resp = await client.get(
        "/api/v1/admin/configs",
        headers={
            **admin_headers,
            "X-Forwarded-For": "8.8.8.8, 10.0.0.2",
        },
    )
    assert resp.status_code == 200
    request_id = resp.headers.get("x-request-id")
    assert request_id
    # 中间件先入队，测试显式等待写协程/drain 后再查库（不依赖 sleep）
    await flush_audit_logs()

    resp = await client.get(
        f"/api/v1/admin/logs/request?keyword={request_id}", headers=admin_headers
    )
    items = resp.json()["data"]["items"]
    assert items, "按 request_id 应能查到本次请求日志"
    row = items[0]
    assert row["request_id"] == request_id
    assert row["ip_address"] == "8.8.8.8"
    # 认证请求的 user_id 落库（中间件经 request.state 读取），nickname 关联显示
    assert row["user_id"] is not None
    assert row["nickname"], "登录请求的日志行应关联出用户昵称"


async def test_request_logs_enqueued_then_flushed(
    client: httpx.AsyncClient,
) -> None:
    """中间件响应后只入队，显式 flush 后才落库（测试不靠 sleep）。"""
    from app.models.audit import RequestLog

    assert audit_log_writer.queued == 0
    resp = await client.get("/api/v1/site-config")
    request_id = resp.headers.get("x-request-id")
    assert request_id
    assert audit_log_writer.queued > 0, "响应返回时应已完成 enqueue 而非直写提交"

    await flush_audit_logs()
    assert audit_log_writer.queued == 0
    async with SessionLocal() as db:
        row = (
            await db.execute(select(RequestLog).where(RequestLog.request_id == request_id))
        ).scalar_one()
    assert row.method == "GET" and row.path == "/api/v1/site-config"
    assert row.status_code == 200 and row.duration_ms is not None
    assert row.extra and "device" in row.extra


async def test_queue_full_drops_get_but_keeps_write_and_exception(
    client: httpx.AsyncClient,
) -> None:
    """队列满：GET 可丢；非 GET 与异常日志兜底直写，不丢。"""
    from app.models.audit import ExceptionLog, RequestLog

    marker = uuid.uuid4().hex[:10]
    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.email == "admin@pigeonoj.dev"))).scalar_one()

    writer = AuditLogWriter(maxsize=1)
    # 先用一条记录占满队列，后续 GET 才落入「队列满可丢弃」分支
    await writer.enqueue(
        RequestLogRecord(
            request_id=f"filler-{marker}", method="POST", path=f"/filler/{marker}",
            status_code=200, user_id=user.id, duration_ms=0,
        ),
        required=True,
    )
    await writer.enqueue(
        RequestLogRecord(
            request_id=f"drop-{marker}", method="GET", path=f"/drop/{marker}",
            status_code=200, user_id=user.id, duration_ms=1,
        ),
        required=False,
    )
    await writer.enqueue(
        RequestLogRecord(
            request_id=f"keep-{marker}", method="POST", path=f"/keep/{marker}",
            status_code=200, user_id=user.id, duration_ms=2,
        ),
        required=True,
    )
    await writer.enqueue(
        ExceptionLogRecord(
            level="error", message=f"boom-{marker}", traceback="tb",
            request_id=f"exc-{marker}", user_id=user.id,
        ),
        required=True,
    )
    assert writer.queued == 1
    await writer.flush()

    async with SessionLocal() as db:
        paths = (
            await db.execute(select(RequestLog.path).where(RequestLog.path.like(f"%{marker}%")))
        ).scalars().all()
        exc = (
            await db.execute(
                select(ExceptionLog).where(ExceptionLog.request_id == f"exc-{marker}")
            )
        ).scalar_one()
    assert not any("/drop/" in p for p in paths)
    assert any("/keep/" in p for p in paths)
    assert exc.user_id == user.id and exc.message == f"boom-{marker}"


async def test_exception_log_enqueued_with_request_meta(
    client: httpx.AsyncClient,
) -> None:
    """未捕获异常：异常日志入队，携带 level / message / traceback / request_id / user_id。"""
    from app.enums import LogLevel
    from app.models.audit import ExceptionLog

    marker = uuid.uuid4().hex[:10]
    async with SessionLocal() as db:
        user = (await db.execute(select(User).where(User.email == "admin@pigeonoj.dev"))).scalar_one()

    async def exploding(scope, receive, send) -> None:
        scope.setdefault("state", {})[REQUEST_STATE_USER_ID] = user.id
        raise RuntimeError(f"boom-{marker}")

    scope = {"type": "http", "method": "POST", "path": "/boom", "headers": [], "state": {}}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        return None

    with pytest.raises(RuntimeError, match=marker):
        await RequestLoggingMiddleware(exploding)(scope, receive, send)
    request_id = scope["state"]["request_id"]
    await flush_audit_logs()

    async with SessionLocal() as db:
        row = (
            await db.execute(
                select(ExceptionLog).where(ExceptionLog.request_id == request_id)
            )
        ).scalar_one()
    assert row.level == LogLevel.ERROR
    assert marker in row.message
    assert "RuntimeError" in row.traceback
    assert row.user_id == user.id


async def test_record_get_logs_switch(
    client: httpx.AsyncClient, admin_headers: dict[str, str]
) -> None:
    """log.record_get_logs 开关：关闭后 GET 不落日志，POST 仍记录，恢复后 GET 恢复记录。

    断言口径：keyword 匹配落库 path（不含 query string），用前后计数对比；
    中间件开关有 10s 进程内缓存，先触发一次 GET 使缓存刷新为关闭值。
    """
    from app.models.system_config import SystemConfig

    # 找到开关行并关闭（PUT /admin/configs 按行 id 更新）
    configs = (await client.get("/api/v1/admin/configs?category=log", headers=admin_headers)).json()["data"]
    switch_row = next(c for c in configs if c["config_key"] == "log.record_get_logs")
    resp = await client.put(
        "/api/v1/admin/configs",
        json={"items": [{"id": switch_row["id"], "config_value": False}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0, resp.text

    async def total_of(keyword: str) -> int:
        resp = await client.get(
            f"/api/v1/admin/logs/request?keyword={keyword}", headers=admin_headers
        )
        return resp.json()["data"]["total"]

    # 重置中间件 10s 开关缓存（模块级状态，上一用例可能残留 True 缓存）
    import app.core.middlewares as _mw

    _mw._record_get_cache[1] = 0.0

    # 触发一次 GET 使缓存刷新为「关闭」
    await client.get("/api/v1/site-config")
    await flush_audit_logs()
    get_total_before = await total_of("site-config")
    post_total_before = await total_of("email-code")

    # 关闭态：GET 不记录
    await client.get("/api/v1/site-config")
    # 关闭态：POST 仍记录（写操作不受开关影响）
    await client.post(
        "/api/v1/auth/email-code",
        json={"email": f"probe-{uuid.uuid4().hex[:8]}@t.local", "purpose": "register"},
    )
    await flush_audit_logs()

    assert await total_of("site-config") == get_total_before, "关闭开关后 GET 不应新增记录"
    assert await total_of("email-code") >= post_total_before + 1, "写操作始终记录"

    # 恢复开启：把配置写回 true，并重置中间件缓存让后续用例立即可见
    resp = await client.put(
        "/api/v1/admin/configs",
        json={"items": [{"id": switch_row["id"], "config_value": True}]},
        headers=admin_headers,
    )
    assert resp.json()["code"] == 0
    _mw._record_get_cache[1] = 0.0
    async with SessionLocal() as db:
        row = (
            await db.execute(
                select(SystemConfig).where(SystemConfig.config_key == "log.record_get_logs")
            )
        ).scalar_one()
        assert row.config_value is True

async def test_admin_logs_deep_pagination(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    """深分页延迟关联：跨页无重叠、总数正确、同 created_at 行全序稳定（不重复 / 不漏行）。"""
    from uuid import uuid4

    from app.models.audit import RequestLog

    # 种子行 path 携带唯一标记，keyword 过滤掉中间件自身写入的请求日志
    run_id = uuid4().hex[:12]

    async with SessionLocal() as db:
        base = datetime(2026, 8, 30, 12, 0, 0)
        # 25 条、其中 3 条时间戳完全相同（决胜列正确性）
        for i in range(25):
            db.add(RequestLog(
                request_id=f"req-{i:03d}", method="GET", path=f"/seed-{run_id}/x/{i}",
                status_code=200, created_at=base if i < 3 else base - timedelta(seconds=i),
            ))
        await db.commit()

    ids_per_page: list[set[str]] = []
    totals: list[int] = []
    for page in (1, 2, 3):
        resp = await client.get(
            f"/api/v1/admin/logs/request?page={page}&page_size=10&keyword={run_id}",
            headers=admin_headers,
        )
        body = resp.json()
        assert body["code"] == 0
        totals.append(body["data"]["total"])
        items = body["data"]["items"]
        assert len(items) == (10 if page < 3 else 5)
        created = [i["created_at"] for i in items]
        assert created == sorted(created, reverse=True)  # 页内时间倒序
        ids_per_page.append({i["id"] for i in items})

    assert totals == [25, 25, 25]
    all_ids = [i for s in ids_per_page for i in s]
    assert len(all_ids) == 25 and len(set(all_ids)) == 25  # 跨页无重叠、无遗漏


async def test_admin_sandbox_status(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    resp = await client.get("/api/v1/admin/sandbox/status", headers=admin_headers)
    assert resp.json()["code"] == 0
    assert resp.json()["data"] == []  # 未注册沙箱节点时为空


async def test_admin_reports(client: httpx.AsyncClient, admin_headers: dict[str, str]) -> None:
    # 预置一条举报（社区模块未实现，直接落库）
    async with SessionLocal() as db:
        from app.models.admin import Report
        u = (await db.execute(select(User).where(User.email == "user@pigeonoj.dev"))).scalar_one()
        report = Report(reporter_id=u.id, target_type="solution", target_id=uuid.uuid4(), reason="疑似抄袭")
        db.add(report)
        await db.commit()
        report_id = report.id

    resp = await client.get("/api/v1/admin/reports", headers=admin_headers)
    assert resp.json()["code"] == 0
    items = resp.json()["data"]["items"]
    row = next(r for r in items if r["id"] == str(report_id))
    assert row["status"] == "pending"
    assert row["reporter_id"] == str(u.id)
    assert row["reporter_nickname"] == "普通用户"

    # 单条举报详情（举报详情页按 id 直接打开）
    resp = await client.get(f"/api/v1/admin/reports/{report_id}", headers=admin_headers)
    assert resp.json()["code"] == 0, resp.text
    assert resp.json()["data"]["id"] == str(report_id)
    assert resp.json()["data"]["target_type"] == "solution"

    resp = await client.post(f"/api/v1/admin/reports/{report_id}/handle", json={"action": "handled"}, headers=admin_headers)
    assert resp.json()["code"] == 0
    # 重复处理 → 3002
    resp = await client.post(f"/api/v1/admin/reports/{report_id}/handle", json={"action": "ignored"}, headers=admin_headers)
    assert resp.json()["code"] == 3002


async def test_admin_submissions_no_cross_join(
    client: httpx.AsyncClient, admin_headers: dict[str, str], user_headers: dict[str, str]
) -> None:
    """全站提交面板（docs/contracts.md §12 /admin/submissions）：多题目场景行数不放大
    （回归：rows_stmt 缺 Problem join 退化为笛卡尔积，同一提交重复多行）。"""
    from app.models.problem import Problem

    # 种子两个已发布题目（跨题场景是放大的必要条件：题目数 ≥ 2）
    async with SessionLocal() as db:
        uid = (await db.execute(select(User).where(User.email == "admin@pigeonoj.dev"))).scalar_one().id
        pids = []
        for title in ("面板题一", "面板题二"):
            problem = Problem(
                title=title, description="D", owner_id=uid, status="published",
                visibility="public", verified_at=datetime.now(),
            )
            db.add(problem)
            await db.flush()
            pids.append(str(problem.id))
        await db.commit()

    # 两个用户各提交一次
    for headers in (admin_headers, user_headers):
        resp = await client.post(
            "/api/v1/submissions",
            json={"problem_id": pids[0], "language": "cpp17", "code": "int main(){}"},
            headers=headers,
        )
        assert resp.json()["code"] == 0, resp.text

    resp = await client.get("/api/v1/admin/submissions", headers=admin_headers)
    body = resp.json()
    assert body["code"] == 0, body
    assert body["data"]["total"] == 2
    assert len(body["data"]["items"]) == 2  # 笛卡尔积 bug 下会被题目数放大为 4
    ids = [i["id"] for i in body["data"]["items"]]
    assert len(set(ids)) == 2
    assert all(i["problem_title"] == "面板题一" for i in body["data"]["items"])
    # 题目归属：全站题（seed 未挂团队 / 组织）
    assert all(i["problem_scope"] == "global" for i in body["data"]["items"])

    # 题目来源筛选：全站题命中、团队 / 组织题为空
    resp = await client.get(
        "/api/v1/admin/submissions?problem_scope=global", headers=admin_headers
    )
    assert resp.json()["data"]["total"] == 2
    for scope in ("team", "org"):
        resp = await client.get(
            f"/api/v1/admin/submissions?problem_scope={scope}", headers=admin_headers
        )
        assert resp.json()["data"]["total"] == 0
        assert resp.json()["data"]["items"] == []

    # problem_id 精确过滤
    resp = await client.get(f"/api/v1/admin/submissions?problem_id={pids[1]}", headers=admin_headers)
    assert resp.json()["data"]["total"] == 0

    for params in (
        {"submission_id": ids[0]},
        {"submission_prefix": ids[0][:8].upper(), "problem_prefix": pids[0][:8]},
    ):
        result = await client.get("/api/v1/admin/submissions", params=params, headers=admin_headers)
        data = result.json()["data"]
        assert data["total"] == 1
        assert data["items"][0]["id"] == ids[0]
        assert data["items"][0]["contest_title"] is None

    from datetime import timedelta
    from app.models.contest import Contest
    from app.models.team import Team
    from app.models.judge import Submission

    async with SessionLocal() as db:
        team = Team(name="面板训练队", creator_id=uid)
        db.add(team)
        await db.flush()
        now = datetime.now()
        contest = Contest(
            title="面板周赛", contest_type="team", team_id=team.id, owner_id=uid,
            rule_type="ACM", start_time=now - timedelta(hours=1), end_time=now,
            register_start_time=now - timedelta(hours=2), register_end_time=now,
        )
        db.add(contest)
        await db.flush()
        db.add(Submission(
            user_id=uid, problem_id=uuid.UUID(pids[0]), code="test", language="cpp17",
            submit_type="contest", contest_id=contest.id, rule_type="ACM", contest_phase="post",
            context_type="team", context_team_id=team.id,
        ))
        await db.commit()

    for source, expected in (("训练", 1), ("%", 0)):
        result = await client.get(
            "/api/v1/admin/submissions", headers=admin_headers,
            params={"source_name": source, "contest_title": "周赛", "problem_scope": "team"},
        )
        data = result.json()["data"]
        assert data["total"] == len(data["items"]) == expected
        if expected:
            item = data["items"][0]
            assert item["team_name"] == "面板训练队"
            assert item["contest_title"] == "面板周赛"
            assert item["rule_type"] == "ACM" and item["contest_phase"] == "post"

    # 行点击入口的详情端点可读（题目管理视角统一入口）
    submission_id = ids[0]
    resp = await client.get(
        f"/api/v1/problems/{pids[0]}/submissions/{submission_id}", headers=admin_headers
    )
    assert resp.json()["code"] == 0

    # 非管理角色 → 2003
    resp = await client.get("/api/v1/admin/submissions", headers=user_headers)
    assert resp.json()["code"] == 2003


async def test_admin_system_status(
    client: httpx.AsyncClient,
    admin_headers: dict[str, str],
    user_headers: dict[str, str],
    monkeypatch,
) -> None:
    """服务器状态快照：admin 只读；依赖探测 / 队列聚合 / 采样元信息结构完整。"""
    from app.schemas.admin import SystemDependencyOut
    from app.services.admin import SandboxService, SystemStatusService

    async def _fake_storage(self) -> SystemDependencyOut:
        return SystemDependencyOut(status="up", latency_ms=1.0)

    # 单测不依赖本机 S3；其余依赖（PG / Redis）走真实探测
    monkeypatch.setattr(SystemStatusService, "_probe_storage", _fake_storage)

    resp = await client.get("/api/v1/admin/system/status", headers=user_headers)
    assert resp.json()["code"] == 2003

    async with SessionLocal() as db:
        await SystemStatusService(SandboxService()).collect(db)

    resp = await client.get("/api/v1/admin/system/status", headers=admin_headers)
    body = resp.json()
    assert body["code"] == 0, body
    data = body["data"]
    assert data["meta"]["sampler_ok"] is True
    assert data["meta"]["sampled_at"]
    assert data["meta"]["app_version"] == "0.1.0"
    assert data["services"]["database"]["status"] == "up"
    assert data["services"]["redis"]["status"] == "up"
    assert data["services"]["storage"]["status"] == "up"
    assert data["services"]["minio"] == data["services"]["storage"]
    assert data["judge"]["pending"] == 0
    assert data["judge"]["judging"] == 0

    assert data["requests"]["window_seconds"] == 300
    assert data["requests"]["total"] >= 0
    assert data["process"]["uptime_seconds"] >= 0
    assert data["process"]["db_checked_out"] >= 0
    assert data["process"]["db_capacity"] > 0
    assert data["requests"]["avg_ms"] >= 0
    assert data["requests"]["p99_ms"] >= data["requests"]["p95_ms"] >= 0
    for field in ("cpu_percent", "memory_used_bytes", "load_1"):
        assert field in data["server"]
