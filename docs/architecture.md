# 架构、规范与安全

> 技术栈、分层架构、编码规范、安全与权限设计、开发协作工作流。
> 数据模型 / API / 错误码见 `contracts.md`，运行与部署见 `operations.md`，前端设计见 `frontend.md`。

## 目录

1. [技术栈](#1-技术栈)
2. [分层架构](#2-分层架构)
3. [模块](#3-模块)
4. [编码规范](#4-编码规范)
5. [安全与权限](#5-安全与权限)
6. [开发协作工作流](#6-开发协作工作流)

---

## 1. 技术栈

| 类别 | 选型 | 版本 | 备注 |
| --- | --- | --- | --- |
| 后端框架 | FastAPI | - | REST 接口 |
| 数据访问 | SQLAlchemy ORM + Alembic | - | Alembic 管理迁移（表结构唯一来源） |
| 判题节点网关 | gRPC（双向流） | - | 节点注册 / 心跳 / 派题 / 回传结果 |
| 数据库 | PostgreSQL | 16 | 业务实体存储 |
| 缓存 | Redis | 7 | 会话热点、邀请链接、限流、节点心跳（Key 见 `operations.md`） |
| 对象存储 | S3 API（boto3，默认 RustFS） | RustFS 1.1.0 | 测试点、SPJ、图片、附件 |
| 代码沙箱 | isolate（IOI 官方） | 2.1 | cgroup v2 记账 + namespace 隔离 |
| 前端 | Vue 3 + Pinia + **shadcn-vue** + Tailwind CSS v4 | - | reka-ui 无头组件（**非 Naive UI**） |
| 代码编辑器 | CodeMirror 6 | - | Lezer 增量高亮 / 语法诊断；展示侧只读代码用 highlight.js 同步高亮 |
| 部署 | Docker Compose | - | |

### 明确不使用的技术

| 技术 | 原因 |
| --- | --- |
| WebSocket / SSE 实时推送 | 榜单前端轮询刷新 |
| Celery / 外部消息队列 | 判题采用进程内 asyncio gRPC 推送网关 |
| 子任务 / 分组加权计分 | 测试点分值一致 |
| per-problem 语言级限制覆盖 | 题目限制以 C++ 为基准，按 `sandbox.languages` 全局比例换算 |
| 独立沙箱日志表 / 独立验题判题表 | 日志归 `request_logs.extra`，验题复用 `submissions` |
| 权限表（`permissions` / `role_permissions`） | 功能权限不落表，应用层按角色 code 分支 |
| Kubernetes / Docker Swarm | Docker Compose 编排 |
| NoSQL 存储业务实体 | 业务实体统一 PostgreSQL；Redis 只放短生命周期数据 |

> 完整「明确不做」清单见 `contracts.md` §13.2。

---

## 2. 分层架构

```text
api/v1（路由）→ services（业务）→ repositories（仓储）→ models → Database
                    └────────────→ core（横切：db / redis / 存储 / 异常 / 依赖注入 / 日志）
                                    rpc（判题网关基础设施：gRPC · 节点注册 · 巡检；gen/ 为生成代码）
                                    utils（纯工具：安全 · 响应 · 分页 · 校验）
                                    enums（全局枚举常量）
```

| 层 | 目录 | 职责 | 绝对不能做 |
| --- | --- | --- | --- |
| 路由层 | `app/api/v1/` | 解析请求、声明鉴权依赖、调用服务、返回信封 | ❌ 业务逻辑、SQL |
| 业务层 | `app/services/` | 业务规则、校验、编排、RBAC 分支 | ❌ 处理 HTTP 细节、手写 SQL |
| 仓储层 | `app/repositories/` | 数据访问（纯 CRUD）+ 审计日志写入助手 | ❌ 业务规则分支 |
| 判题网关 | `app/rpc/` | gRPC 网关、节点注册表、负载均衡派发、巡检循环 | ❌ 处理 HTTP 细节 |
| 模型层 | `app/models/` | ORM 表模型（按域拆分，聚合包注册 metadata） | ❌ 依赖 services / repositories / rpc / api |
| 契约层 | `app/schemas/` | Pydantic 请求 / 响应模型 | ❌ 依赖 services / repositories / rpc / api |
| 枚举层 | `app/enums/` | 全局枚举常量 | ❌ 依赖任何应用层 |
| 核心设施 | `app/core/` | database / redis / storage / exceptions / dependency / middlewares / log / init_app / i18n | — |
| 工具层 | `app/utils/` | security / response / pagination / validation / datetime 纯函数 | ❌ 依赖 api / services / repositories / rpc / models / schemas |

### 依赖方向

永远向下且无环，由 `src/backend/scripts/check_import_rules.py` 机械检查：

- **`app/api/` 是最上层**：任何非 api 层 import `app.api` 即违规
- **models / schemas / enums 纯净**：不依赖 services / repositories / rpc / api
- **utils 不 import** api / services / repositories / rpc / models / schemas（允许 core）
- **路由层依赖一律经 `app/api/deps.py`**：认证身份（get_current_user 等）与 `XxxServiceDep` 服务 Provider 均从 deps 导入；禁止直接 import `app.services` / `app.rpc`、禁止构造 Session / Service / Repository（含 `SessionLocal` / `get_db` / `REGISTRY`）、禁止路由直接 import `app.core.dependency`。deps 是路由层唯一依赖装配点（应用端口 `ContestSubmissionPort / SubmissionDispatchPort / ProblemDetailPort / UserViewPort` 在 `app/services/ports.py`，角色端口 `GlobalRolePort / TeamRolePort / OrgRolePort` 在 `app/access/ports.py`，均由 deps 装配）；同一请求内多个 Provider 共享请求级 db 会话（FastAPI 依赖缓存）。**事务提交归属 Service**：`get_db` 出口统一 commit，路由禁止 `commit/rollback/flush`；仅「commit 后派发判题」「commit 后失效榜单缓存」「配置落库后同步 Redis」的用例在 Service 内先提交再执行后续动作
- **服务层依赖模块顶部导入**：repository / model / enum / 协作 service 一律顶部 import；函数体内局部导入仅用于**打破真实循环依赖**或生成代码条件兜底，且必须注明原因
- **时间统一走 UTC**：写入 `TIMESTAMPTZ` 与过期判定一律用 UTC aware 时间；新增代码优先用 `app.utils.datetime.utcnow()`，外部 / 历史 naive 时间经 `ensure_utc()` 归一，禁止无时区 `datetime.now()`
- **组合根**：`app/__init__.py`（create_app 工厂）、`app/core/init_app.py`（路由注册）、`app/api/deps.py`（HTTP 边界唯一依赖装配点）。例外：`app/core/middlewares.py` 的独立审计会话、`tests/` 与 `scripts/`（测试与工具链可直构）
- **上下文协作用显式端口**：判题终态回写只经 `ProblemService.on_submission_finalized`（通过率计数 + 验题状态机）与 `ContestService.on_submission_finalized`（榜单）/ `full_score_for`；赛制在交题时由比赛上下文快照进提交行，judge 不回查 Contest 模型。由 `check_import_rules.py` 规则 6 守护；出现第三个订阅方时再引入领域事件总线

### 代码组织

```text
src/backend/
  run.py                      # 开发启动入口（uvicorn app:app --reload）
  run_background.py           # 生产 gateway / scheduler 独立进程入口
  backend.toml                # 后端配置（.env / 环境变量可覆盖）
  app/
    __init__.py               # create_app() 工厂（开发 all 合并运行，生产 api 仅启动 HTTP 相关任务）
    settings/config.py        # 配置加载
    api/v1/                   # 路由层（base.py + 资源文件；teams/ 与 admin/ 按子域拆包）
      base.py users.py files.py problems.py problem_sets.py contests.py
      judge.py orgs.py community.py
      teams/  base / members / invites / applications / problems / problem_sets / contests
      admin/  users / configs / logs / sandbox / reports / community / tags / problems / contests / problem_sets / teams / orgs
    access/                   # 授权内核：context / decision / policy / ports + policies/<resource>
    services/                 # 简单域单文件：file / judge / roles / system_config / tag / ports
    services/admin/           # 管理域：config / logs / sandbox / reports / teams
    services/contest/         # 比赛域：service + scoring + base / queries / submissions / registration / management / board + team/
    services/problem/         # 题目域：service + verification + importer + detail / case_state / counters / permissions / verification_ops / cleanup / views / bookmarks + base / crud / cases / organization / verify_cases + team/
    services/problem_set/     # 题单域：service + base / crud / queries / submissions + team/（团队题单用例）
    services/community/       # 社区域：service + base / solutions / comments / plaza_posts / reports / admin / presenters / cooldown / constants
    services/team/            # 团队域：service + base / scope / crud / queries / views / summary / invites / applications / members
    services/org/             # 组织域：service + base / crud / queries / views / members / teams / problems / admin
    services/user/            # 用户域：service + base / profile / social / admin + auth_base / auth_cases / constants / email
    services/ports.py         # 跨上下文 Protocol 端口（*Port）集中定义
    repositories/             # 聚合仓储 + 查询仓储（role / contest_lifecycle / contest_ranking / contest_submission / audit / ...）
    rpc/                      # judge_gateway.py judge_jobs.py + gen/（生成代码，勿手改）
    enums/                    # user.py problem.py judge.py contest.py team.py org.py ...
    models/                   # __init__.py 聚合注册全部表
    schemas/                  # Pydantic 契约
    core/                     # database / redis / storage / storage_catalog_io / exceptions / dependency / middlewares / i18n + locales/
    utils/                    # security / response / pagination / validation / datetime
```

---

## 3. 模块

| 模块 | 职责 | 主要实体 |
| --- | --- | --- |
| 认证 / 用户中心（users） | 注册登录、账号生命周期、偏好、全局角色、封禁、社交关注 | `users`、`user_sessions`、`user_follows`、`roles`、`user_roles` |
| 组织（orgs） | 组织、成员、组织题库（组织 = 内容所有者） | `organizations`、`org_members` |
| 团队（teams） | 团队、邀请、成员、角色（挂在组织下） | `teams`、`team_members`、`team_member_applications` |
| 题库（problems） | 题目统一管理 | `problems`、`test_cases`、`problem_tags`、`problem_verifications` |
| 题单（problem-sets） | 全站 / 团队题单 | `problem_sets`、`problem_set_items` |
| 团队作业（homeworks） | 成员和题目快照、进度、成绩 | `homeworks`、`homework_problems`、`homework_members` |
| 比赛（contests） | 比赛、报名、榜单 | `contests`、`contest_problems`、`contest_registrations`、`contest_rankings`、`contest_board_snapshots`、`contest_virtual_sessions`、`contest_virtual_participants` |
| 判题（judge） | 提交 / 调度（gRPC 节点网关） | `submissions`、`submission_test_case_results`，语言策略来自 `system_configs` |
| 社区（community） | 官方题解展示、题解分享、广场（广场内容）、评论、举报 | `solutions`、`posts`、`comments`、`reports`、`plaza_posts` |
| 信箱（inbox） | 互动与系统通知、一对一私信、收信偏好和拉黑 | `notifications`、`conversations`、`conversation_members`、`messages`、`inbox_settings`、`user_blocks`、`system_events`、`system_receipts` |
| 管理 / 运维（admin） | 站点 / 认证 / 比赛 / 沙箱配置、日志、举报处理 | `system_configs`、`request_logs`、`login_logs`、`exception_logs`、`access_changes` |

> 领域关系与各模块数据模型 / 端点见 `contracts.md`。

---

## 4. 编码规范

### 命名

| 对象 | 规范 | 示例 |
| --- | --- | --- |
| 文件 / 目录 | snake_case | `problem_service.py` |
| 类 | PascalCase | `ProblemService` |
| 函数 / 变量 | snake_case | `create_problem` |
| 常量 | UPPER_SNAKE_CASE | `MAX_CODE_BYTES` |
| 数据库表 / 列 | snake_case 复数表名 | `problems`、`user_id` |
| API 路径 | kebab-case 复数名词 | `/api/v1/problem-sets` |

### Python

- 枚举字段用 `VARCHAR(n)` + CHECK 约束（SQLAlchemy 侧可用 `Enum`），语义见 `contracts.md`
- 空值用 `None` 表示「无」
- 响应类型统一走 `ApiResponse[T]` / `PaginatedResponse[T]`：路由以 `response_model` 声明；Service 返回 Pydantic 响应模型；禁止手工拼装响应字典或在出口 `model_dump`
- 跨模块只 import 对方 service / repository 的公开类与函数

### 错误处理

- 错误码分段：`10xx` 参数 / `20xx` 认证 / `30xx` 资源 / `40xx` 频控 / `50xx` 系统 + 模块专属码（见 `contracts.md` §1.2）
- Repository 层将数据库错误转为业务错误；Service 层不抛驱动错误
- 未捕获异常由 `core/exceptions.py` 兜底转信封；禁止依赖 Starlette 默认纯文本 500
- API 响应不暴露堆栈跟踪、测试点期望输出或敏感信息

### 数据访问与迁移

- 表结构变更必须创建 Alembic 迁移（up/down）；迁移 SQL 是表结构唯一来源
- 查询显式列出所需列，不用 `SELECT *`
- 列表查询只投影摘要所需列，过滤 / 计数 / 分页下推 SQL；题面、运行输出等大字段仅详情读取或显式 `defer`
- 所有用户数据查询必须带 `WHERE user_id = ?`

---

## 5. 安全与权限

### 5.1 角色与作用域

| 作用域 | 角色 code | 说明 |
| --- | --- | --- |
| global | `admin` | 系统管理员（全站内容兜底） |
| global | `user` | 普通用户（默认） |
| org | `org_admin` | 组织管理员 |
| org | `org_member` | 组织成员 |
| team | `team_creator` | 团队创建者 |
| team | `team_admin` | 团队管理员 |
| team | `team_member` | 团队成员 |

- 统一由 `roles`（静态种子）+ `user_roles`（运行时授权）承载；`scope` 标定全局 / 组织 / 团队，`object_id` 标定生效对象
- 功能权限不落表，中间件装载角色后按角色 `code` 在应用层分支判定
- `org_admin` ⊇ `org_member`；`team_creator` ⊇ `team_admin`（创建者额外含「分配管理员」）
- 组织 / 团队角色仅在对应资源上下文叠加判定；一个用户可加入多个组织 / 团队并持不同角色
- 一个用户的**全局角色恰好一个**（admin / user 互斥）

### 5.2 角色职责

| 角色 | 职责 |
| --- | --- |
| `admin` | 平台治理：用户管理、系统配置、运维、全站题目 / 题单 / 公开比赛、组织创建与解散 |
| `user` | 浏览题目 / 题单 / 比赛、提交（默认角色）；经组织 / 团队角色获得组织题库与团队空间能力 |
| `org_admin` | 组织成员管理（拉人 / 移出 / 授管理员）、组织信息、组织内建团队、组织题库读写、预设题单管理 |
| `org_member` | 组织题库全量读写 |
| `team_creator` | 团队内全部管理，含「分配管理员」 |
| `team_admin` | 同 team_creator，但不含「分配管理员」 |
| `team_member` | 查看团队题单 / 比赛、提交 |

组织成员是完全互信的出题组，共同维护全部组织题和草稿，均可编辑、验题、发布和归档。组织管理员额外负责组织治理、建队和预设题单管理。站点管理员具有组织管理权和指定的平台治理、后台监督能力。团队日常教学必须具有目标团队角色，平台身份不替代在册成员、作业名单或参赛资格。

### 5.3 权限矩阵

| 功能 | user | admin | org_admin | org_member | team_creator | team_admin |
| --- | --- | --- | --- | --- | --- | --- |
| 用户中心 | 是 | 是 | 是 | 是 | 是 | 是 |
| 用户管理 | 否 | 是 | 否 | 否 | 否 | 否 |
| 创建 / 解散组织 | 否 | 是 | 否 | 否 | 否 | 否 |
| 组织成员管理 | 否 | 是 | 是（本组织） | 否 | 否 | 否 |
| 创建团队 | 否 | 是 | 是（本组织内） | 否 | 否 | 否 |
| 组织题库读 | 否 | 是 | 是 | 是 | 否（非组织成员不可见） | 否（同左） |
| 组织题库写 | 否 | 是 | 是 | 是 | 否 | 否 |
| 预设题单读 | 否 | 是 | 是 | 是 | 否（非组织成员不可见） | 否（同左） |
| 预设题单管理 | 否 | 是 | 是 | 否 | 否 | 否 |
| 团队导入预设题单 | 否 | 是（须同时为团队管理者） | 是（须同时为团队管理者） | 否 | 是（须同时为来源组织管理员） | 是（同左） |
| 创建全站题 / 题单 / 公开比赛 | 否 | 是 | 否 | 否 | 否 | 否 |
| 生成团队邀请链接 | 否 | 否 | 否 | 否 | 是 | 是 |
| 分配团队管理员 | 否 | 是（治理兜底） | 否 | 否 | 是 | 否 |
| 管理团队题单 / 比赛（团队题只读） | 否 | 否 | 否 | 否 | 是 | 是 |
| 查看公开比赛 | 是 | 是 | 是 | 是 | 是 | 是 |
| 查看所在团队比赛 | 是 | 是 | 是 | 是 | 是 | 是 |
| 系统配置 / 运维面板 | 否 | 是 | 否 | 否 | 否 | 否 |
| 使用代码编辑器 | 是 | 是 | 是 | 是 | 是 | 是 |

> 接口权限标注角色 code（逗号分隔）；`public` = 无需登录，`auth` = 登录即可，`owner` = 资源所有者本人。**前端显示不是权限校验的替代品。**
> 资源级所有权与可见性规则见 `contracts.md` §3。

### 5.4 越权规则

- 用户**私有数据**查询必须带 `WHERE user_id = ?`（当前登录用户）；公开社交字段与关注 / 粉丝列表按 `contracts.md` §4.2.1 显式公开，不适用本人所有权约束，但不得返回邮箱、账号状态、登录信息或编辑器偏好
- 团队授权统一由角色仓储关联团队和成员表，单条与批量查询均要求团队启用、本人在册、具有该团队的对应角色。未知角色层级拒绝。团队创建者与站点管理员的治理动作仍单独按 `TeamPolicy.CONTROL` 判定。
- 题单、作业和比赛先校验容器权限及题目归属，再用 `ProblemPolicy.distributed_gates` 校验发布状态及题目与团队所属组织的有效关联；直接编排到容器的组织题无需额外团队引用。正式赛和虚拟赛沿用比赛窗口，未报名者赛后只能看公开题。团队题单排行、提交列表及源码详情均须校验提交来源为本团队。
- 团队资源查询必须带 `WHERE team_id = ?`；全站比赛详情 / 榜单的团队门对全局 admin 放行只读兜底，团队前缀端点仍仅按团队角色判定
- 提交 `contest_id` 由服务端从请求上下文推导，不信任客户端传入
- 赛前测试由 ContestPolicy 判定，只有比赛管理者可提交。正式统计只接受 official，测试结果不产生做题统计或榜单副作用。
- 虚拟比赛的创建、分享链接访问、加入、读题、榜单和提交均复用原赛策略并校验全部题目的访问及提交资格。链接不授予权限。团队赛须有当前团队角色，退出团队后立即失去访问资格。虚拟场次与原赛、参与者、题目和提交的关联由服务端核验。创建者无额外管理权限；赛前/未加入禁止查看提交，赛中仅本人，赛后仅本场参赛者可查看本场全员提交明细及代码。原赛提交列表及详情不展示虚拟记录。
- 站点管理员通过独立的 `/admin/virtual-sessions` 接口只读查看参赛名单、真实榜单和提交摘要。榜单和提交记录仅取指定场次的数据。此入口不加入场次、不读写参赛者的回放缓存、不改变封榜状态。提交详情仍走原有后台权限校验。
- 团队作业在团队角色和在册校验后检查作业名单、题目及时间窗。作业提交按 homework_id 隔离，成员成绩按当前在册名单和本次作业记录计算。提交类型与关联 ID 由服务端决定。
- 团队作业的成员成绩分页仅团队管理者可查，限定作业名单与在册成员的交集。自主组题复用团队编排范围。选用组织预设题单需团队管理与所属组织管理双重权限，不能跨组织，作业快照不创建额外的团队题目引用或扩大裸题访问范围。
- 站点管理员通过独立的 `/admin/homeworks` 接口跨团队查看作业和同口径成绩。仅可调整时间与补交、题解入口设置，已解散团队只读。后台权限不授予团队作答或提交资格。
- `submit_type=verify` 须校验 `verification.verifier_id` 与当前用户一致
- 团队比赛交题必须过 `ContestPolicy.SUBMIT` 的团队成员门；退队 / 被踢后即使报名记录残留也不再具备交题能力
- 团队题单仅团队成员可见，owner 身份不得绕过团队成员门；全局 `GET /problem-sets/{id}` 不返回团队题单
- 预设题单仅组织成员可见，owner 身份不得绕过组织成员门；全局 `GET /problem-sets/{id}` 不返回预设题单
- 团队导入预设题单必须双门：团队管理者 + 来源组织管理员；目标团队必须归属来源组织（跨组织不互通），同团队同来源只导入一次
- 按邮箱查找用户仅限 `org_admin` / 站点 `admin`，必须**完整邮箱精确匹配**，只返回 id / email / nickname / avatar_url 等最小字段；社交昵称搜索 `GET /users/search` 仅登录用户可用，按昵称模糊匹配、最多 20 条、只返回公开社交字段（不含邮箱与账号状态），不得用于邮箱枚举
- **关注与资源授权隔离**：收件人是否关注发件人只用于私信接收偏好和首次聊天条数限制。`user_follows` 不参与任何 `app/access` 策略；不得以关注关系放行题目 / 题单 / 比赛 / 团队 / 提交详情，也不得因关注生成通知或动态流。关注 / 粉丝列表只展示 active / frozen 账号，封禁 / 注销账号的关系行保留但隐藏，恢复后重新出现
- 返回用户对象必须排除 `password` 字段
- 权限判定统一走 `app/access`（授权内核）：`Actor × AccessRequest(Resource / Action / Scope / Environment) → AccessDecision`；题目 `ProblemPolicy`、题单 `ProblemSetPolicy`、比赛 `ContestPolicy`、团队 `TeamPolicy`、内容 `ContentPolicy` 派生策略必须声明 `actions`，`PolicySet` 对未声明动作默认拒绝（fail-closed）；业务服务只经 `require(...)` / `PolicySet.decide(...)` 执行，不各自拼可见性条件
- 多个策略经 `PolicySet(resource, *scope_policies)` 组合，`ScopePolicy` 按 `scope_kinds` 自动应用且只允许收紧（`tighten`），不得扩大权限；字段裁剪统一用 `AccessField`，入口可见性用 `AccessDecision.entry_visible`
- 角色查询只经 `app/access/ports.py` 的 `GlobalRolePort` / `TeamRolePort` / `OrgRolePort`（`RoleService` 实现），`Actor.load` 只接收端口（不接触 DB）且 `global_roles` 必填；请求内统一经 `ActorScope._actor_for` 装配，端口缺失抛错而非静默降权
- 团队 / 组织作用域门统一经 `require_team_role` / `require_org_role` / `require_site_admin`；站点 admin 在 `Actor.has_org_roles(include_site_admin=True)` 中视同组织成员
- 列表可见性由 `ProblemPolicy.visibility_filter` 产出 `ProblemVisibilityFilter`，仓储只执行过滤；业务服务不得直连 `RoleRepository` 或导入 access 内部模块（`check_import_rules.py` 规则 9/11/13 守护）。新增业务权限扩展 `Action` / Policy 即可，不改调用点
- 信箱按登录身份限定收件人、会话成员和已读位置。管理员无权浏览其他人的会话。私信不支持举报，管理员也没有独立的私信证据接口；不记录私信正文到日志。私信图片在独立存储前缀下，只有相关会话成员可读取，禁止从公开图片接口读取。互动通知与评论同事务写入，读取时重新检查原文可见性。团队申请与管理者的审核提醒同事务写入；团队审批和举报处理锁定待处理记录，与个人系统通知同事务提交。管理者权限被撤销时，读取历史申请通知不会返回审核入口。全站系统通知仅限站点 admin 发布，用户只能查询本人收到的事件、修改本人的已读状态。
- 内容类资源（题解 / 评论 / 广场内容）统一经 `ContentPolicy` 派生的 `SolutionPolicy` / `CommentPolicy` / `PlazaPostPolicy` 判定：`MANAGE` 仅作者本人（编辑），`MODERATE` 作者本人或站点 admin（下架 / 治理），未公开内容 `VIEW` 拒绝按 404 处理、不泄漏存在性；业务服务禁止用 `is_owner + _is_site_admin` 组合手写拒绝
- 团队控制与加入申请经 `TeamPolicy`：`CONTROL` 仅团队创建者或站点 admin（解散 / 分配管理员），`APPLY` 公开团队放行、私有团队要求邀请链接；团队日常管理门（编辑 / 踢人 / 申请审核）仍经 `require_team_role`，不借 Policy 扩大 admin 兜底范围
- 兼容的团队题目引用接口的来源池经 `ProblemPolicy.REFERENCE`：全站公开题放行，组织题要求 `GATE_ORG`（调用方确认组织成员资格后置位）；`ProblemRepository.get_referenceable` 只做数据过滤兜底
- 权限拒绝统一出口：资源授权经 `require(...)` / `PolicySet.decide(...)`，站点级门经 `require_site_admin`，团队 / 组织门经 `require_team_role` / `require_org_role`。`_is_site_admin` / `has_team_roles` / `has_org_roles` 只用于布尔分支（展示 / owner-or-admin 组合），不得再自行 `raise APIError(AUTH_FORBIDDEN)`；`check_import_rules.py` 规则 14 强制「`AUTH_FORBIDDEN` 必须同函数经 require 出口」，业务不变量（不能移除自己 / 创建者、邀请过期、状态冲突）逐条登记在 `ACCESS_RAISE_ALLOWLIST`
- `Scope` 只表达作用域（在哪），比赛状态 / 时间 / 已通过门控走 `Environment`（当下什么状态）；上下文放行统一用 `Environment.gates`（`GATE_VISIBILITY` / `GATE_ORG`），不再使用布尔 bypass 参数
- 个人中心以本人有效交互和当前练习权限共同授权。角色仓储统一生成有效团队成员关系，个人练习使用请求级 `PracticeEligibilityFilter`（可见性属性 + 服务端时间快照），由 `repositories/problem_access.py` 的 SQL 谓词统一完成资格筛选与直达权限标记，`ProblemPolicy.practice_routes` 仅将已获授权的候选转换为本次操作所需门控。错题本、检索、个人统计和详情复用该判定；SQL 与单资源策略以差分用例校验一致性。有效团队引用和符合原赛权限的赛后比赛只提供练习资格，个人中心不选择团队或比赛，不改变提交来源。本人代码与结果独立于当前读题权，失权时隐藏实时题名和标签。
- 业务服务之间传递请求内 ProblemGrant，绑定用户、题目、操作，交题时还核对团队和作业。授权内核负责还原 Environment。个人练习来源仅由个人入口生成。管理题目允许查看授权范围内的提交摘要，查看源码必须另外校验本人或站点管理员。团队题单、比赛和作业使用各自的记录范围。
- 团队题单、比赛和自主组题作业的新增题目均通过同一编排授权来源池校验：已发布的公开题、合法既有团队引用，以及操作者具有有效组织权限的所属启用组织题。题单、比赛保存时允许保留本容器内已经编排且仍属于有效所属组织的已发布题目，不因保留能力将该题加入其他容器。选用组织预设题单直接布置作业须有该组织管理权，无需预先引用，且不授予团队裸题访问权。

活动的提交范围统一使用 `SubmissionScope`。正式赛由 `SubmissionPolicy` 转换比赛决策，虚拟赛使用 `VirtualContestPolicy`，作业使用 `HomeworkPolicy`。这些函数在所属资源和成员校验后计算范围，提交查询和详情均重新判定。题目管理列表中的源码查看能力与活动范围独立。

### 5.5 沙箱安全

- SQLite 仅在节点 isolate 内由受信入口调用 Python 3.12 自带的 SQLite 库。每次只连接一个 `:memory:` 库，初始化和提交使用相同的授权回调及资源上限。禁用扩展、附加库、外部文件函数、用户 PRAGMA、TEMP 对象和虚拟表。临时计算使用内存，脚本不经过 CLI。参见 [SQLite 安全建议](https://sqlite.org/security.html) 与 [授权回调](https://sqlite.org/c3ref/set_authorizer.html)。
- 普通提交的沙箱只能看到当前输入、选手源码和执行入口。节点在沙箱外比对有界的逻辑快照和查询文本，参考 SQL 只在独立验题任务中运行。主站仅校验协议、版本并保存私有产物，禁止把标准库、参考代码和隐藏输出下发给选手。

- 代码执行**仅在 isolate 沙箱**进行；限制 CPU / 内存 / 时间 / 进程 / 文件系统 / 网络，限制输出大小、磁盘配额、CPU 核数
- 每次调用前清空 box 可写区；作业目录只读挂 `/box/prog`，测试点只把**当前测试点 stdin 单文件**暂存到独立目录后只读挂 `/box/data`（不挂整个 cases 目录，用户程序读不到其他测试点期望输出）；SPJ 源码/二进制在独立工作目录编译与运行，不随用户 `/box/prog` 暴露；stdout / stderr 由内核 `--fsize` 封顶并按上限截断后判 OLE
- 默认禁止网络访问（禁外网 / 禁内网元数据）
- 代码和测试点由节点从内部存储准备到本地临时目录；不提供用户可控 URL 执行接口，不接受内联测试点 payload
- **后端进程不执行任何用户代码**；经 gRPC 网关派发到节点执行，后端仅承担注册认证、负载均衡、结果落库
- 生产仅扩容 API Worker。单个 gateway 保存节点连接、在途任务、自测 Future 和全局容量，单个 scheduler 执行比赛推进与系统采样。Redis Pub/Sub 只唤醒网关，持久化队列为 PostgreSQL 的 pending 提交，原子认领规则不变。
- API 和 scheduler 经独立内部 gRPC 端口查询节点，API 自测也走该端口。内部调用携带独立随机令牌，限受信内网，不经公网反代。判题节点仅连接原节点端口。
- 判题网关按连接校验消息归属：判题结果 / 自测结果只接受本节点 in-flight 请求；`FetchProblemData` 只允许拉取本节点在途作业对应的题目与数据版本；节点 ID 需匹配安全格式，活跃同 ID 连接不允许被新连接顶替；公网网关未启用 TLS 时节点拒绝启动、后端启动告警
- 节点回传结果按契约枚举 / 数值范围校验（越界或非法整体判 `system_error`）；`test_case_id` 必须属于本次下发作业；每次派发生成 `dispatch_token`，结果按 `judging + 令牌` 原子消费，重派后旧执行者的迟到结果被拒；管理页写回 `node.toml` 对字符串做完整 TOML 转义
- 节点管理页默认只绑回环（compose 映射 `127.0.0.1:18080`）；不执行用户代码、不代理任意 URL，仅 TCP 探测所填网关 host:port；注册令牌只回掩码

### 5.6 凭证与密钥

- 密码、会话 Token 哈希存储（bcrypt / argon2）；会话以 `user_sessions` 为权威，Redis 仅热点缓存且缓存故障时降级查库
- 认证用户快照（`user:snapshot:<id>`，15s）仅用于只读路径；资料 / 改密 / 换绑 / 封禁 / 注销必须回源 DB，变更后主动失效
- 修改密码保留当前会话、撤销其他设备会话；重置密码撤销全部会话；均同步清理 Redis 热点与节流缓存
- 邮箱验证码、验题邀请链接存 Redis（短 TTL，不落库）
- 不硬编码密钥 / token / 密码 / URL；不在日志记录敏感信息
- 配置值（如 `*.password`）管理接口一律掩码返回，提交掩码值视为未修改

### 5.7 上传与文件

- 文件统一按内容 sha256 寻址通过 `app/core/storage.py` 的 S3 适配器写入对象存储（`blobs/{public|private|inbox}/{sha256}`），上传先 `stat` 命中即复用（秒传 / 去重），不信任客户端路径
- 类型白名单 + 大小上限（头像 ≤2MB、测试点 ≤8MB、插图 ≤5MB、题目包导入 ZIP ≤256MB 仅 admin）
- 题目包（FPS / Polygon / Kattis-ICPC）统一经安全 ZIP 读取：拒绝路径穿越 / 符号链接 / DTD 与实体 / 自定义 YAML 标签；解压总量 ≤256MB、文件数 ≤10000；包内 build / run / validator 一律不执行，SPJ 仅落库由判题节点在 isolate 内编译执行
- Polygon HTML 题面在导入侧经 nh3 白名单净化；Markdown 题面保留代码块原样，由渲染侧 DOMPurify 净化。用户内容仍保持 markdown-it `html:false`，仅题面 / 官方题解等受管内容启用 HTML
- 图片解码预算 40MP（宽×高，头部校验先于 `img.load()`），上传与按需缩略图共用 2 路解码信号量；超限拒绝（防 5MB 压缩包构造的像素炸弹）
- 上传频控按用户 Redis 固定窗口（头像 / Logo ≤10 次/小时、公共图片和私信图片合计 ≤30 次/小时，超次 4002）；校验失败不计配额
- 共享 blob 不随引用解除而删除。PostgreSQL 持久化对象元数据和引用来源；业务写入同一事务按来源记录维护边，历史测试点的每一行都保留引用。定时任务不再修剪历史测试点或删除存储对象。
- 测试点文件仅判题服务内部可读，不向前端暴露下载 / 预签名 URL

### 5.8 提交与频控

- 提交统一在 `SubmissionService` 前置校验：语言白名单（`sandbox.languages`）→ user + problem 冷却（4001，`judge:cooldown:`）→ 全局判题并发上限（4002）；练习 / 比赛 / 题单 / 团队入口同口径；代码 ≤64KB（UTF-8 字节）
- 新密码 NFC 规范化后至少 6 个 Unicode 码点并按 UTF-8 字节校验 ≤72（bcrypt 上限）；带版本标记的哈希按 NFC 验证，历史无标记 bcrypt 按原文字节验证，不自动重哈希
- 登录失败超次只冻结当前状态为 `active` 的账号（`frozen` + `frozen_until = now + 15 分钟`，冻结期拒绝登录）。到期只恢复数据库中仍处于过期短时冻结的账号；不覆盖管理员封禁、人工冻结或账号注销。

### 5.9 用户代码保护

- 未经用户确认不得覆盖、替换其代码，避免误改现有内容。

---

## 6. 开发协作工作流

> 文档是「唯一真相来源」，代码必须服从文档。

### 6.1 读取策略

按任务范围读，不读全部。必读 `AGENTS.md` → 与本任务相关的 `docs/`：

| 任务 | 先读 |
| --- | --- |
| 写后端代码 | 本文件 + `contracts.md` |
| 改前端 | `frontend.md`（涉及 API / 权限时加读本文件 + `contracts.md`） |
| 改表结构 / API / 错误码 | `contracts.md` |
| 改配置 / 环境 / 测试 / 部署 | `operations.md` |
| 改题目导入 / 导出格式 | `problem-formats.md` + `contracts.md` §7.8 |
| 涉及越权 / 安全 | 本文件 §5 |

信息不足先提问，不猜测。

### 6.2 标准工作流

1. **理解现状**：读相关文档
2. **确认**：复述理解、列出将改的文件、简述方案
3. **小步实现**：每次最小有用变更；遵循分层与前端设计系统
4. **验证**：按 `operations.md` 运行最相关测试；命令不可用时明确说明
5. **同步文档**：对照下表更新受影响文档

### 6.3 变更 → 文档同步映射

| 变更类型 | 必须更新 |
| --- | --- |
| 新增 / 修改 API | `contracts.md` 对应模块节（端点 + 错误码） |
| 表结构 / 字段 / 索引 | `contracts.md` 对应模块节 + 创建迁移 |
| 新增错误码 | `contracts.md` §1.2（通用）或模块节（专属） |
| 业务行为 / 验收条件 | `contracts.md` 对应模块节 |
| 权限角色 / 越权规则 | 本文件 §5 |
| 技术栈增删 | 本文件 §1 |
| 编码 / 分层规范 | 本文件 §2 / §4 |
| 前端设计系统、布局、组件交互、i18n | `frontend.md` |
| 测试命令 / 策略、环境变量、部署、Redis Key | `operations.md` |
| 题目包格式 / 导入导出语义 | `problem-formats.md` + `contracts.md` §7.8 |

### 6.4 输出报告格式

```markdown
## 变更摘要
（一句话：做了什么、为什么）

## 代码变更
- `path/to/file.py` — 变更说明

## 文档同步检查
| 文档 | 状态 | 说明 |
| --- | --- | --- |
| docs/architecture.md | ✅/⬜/❌ | … |
| docs/contracts.md | ✅/⬜/❌ | … |
| docs/operations.md | ✅/⬜/❌ | … |
| docs/frontend.md | ✅/⬜/❌ | … |

## 验证
- 运行：`pytest` — ✅ 12 passed
- 跳过：`npm test` — 原因：本次仅改后端
```

状态：✅ 已更新 | ⬜ 无需更新 | ❌ 需要更新（说明原因）。

### 6.5 禁止事项

- ❌ 不读文档直接写代码
- ❌ 字符串硬编码（用常量声明）、魔法变量、直接用字典而不是类
- ❌ 改代码行为但不更新对应文档
- ❌ 引入 §1「明确不使用」列表中的技术
- ❌ 无充分理由推翻已有架构决策
- ❌ 谎称测试通过（没运行就说通过）
- ❌ 业务逻辑写进 Route 层；SQL 写进 Service 层之外
- ❌ API 响应暴露堆栈跟踪、测试点期望输出或敏感信息
- ❌ `SELECT *` 查询；用户数据不带 `WHERE user_id = ?`
- ❌ 未经用户确认擅自覆盖用户代码
