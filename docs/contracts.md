# 数据模型与 API 契约

> 全站唯一的接口 / 数据模型契约。改表结构、API、错误码、权限门之前读本文件。
> 表结构的**唯一事实来源**是 `src/backend/alembic/versions/` 下的迁移 SQL；本文件是其文档化说明，两者必须同步。

## 目录

1. [通用约定](#1-通用约定) — 信封、错误码、分页
2. [领域模型总览](#2-领域模型总览)
3. [跨域规则](#3-跨域规则) — 所有权、可见性、编排候选（只在此处定义）
4. [用户与认证](#4-用户与认证)
5. [组织](#5-组织)
6. [团队](#6-团队)
7. [题库](#7-题库)
8. [题单](#8-题单)
9. [比赛](#9-比赛)
10. [判题与沙箱](#10-判题与沙箱)
11. [社区](#11-社区)
12. [管理 / 运维](#12-管理--运维)
13. [附录：实现状态与明确不做](#13-附录实现状态与明确不做)

---

## 1. 通用约定

### 1.1 响应信封

统一前缀 `/api/v1`，统一信封 `{ code, message, data }`。

```json
{ "code": 0, "message": "ok", "data": { } }
```

- `code=0` 成功；非 0 失败，取值见错误码表（错误码不可为 0）
- 框架参数校验失败（FastAPI 422）由全局异常处理器转为 `1001` / HTTP 400 信封，不返回原生 `{"detail": [...]}`
- **message 语言协商**：业务代码统一抛中文，出口按 `Accept-Language`（`zh-CN` 默认 / `en-US`）经 `app/core/i18n.py` + `app/core/locales/en-US.json` 目录翻译，未命中回退中文；`code` 不受语言影响。前端 `api/http.ts` 自动携带界面语言
- 未捕获异常统一兜底：`IntegrityError` → `3002`（409），未知异常 → `5000`（500，不回传内部细节）；禁止依赖 Starlette 默认纯文本 500

**实现约定**：信封与分页为泛型 Pydantic 契约（`ApiResponse[T]` / `PaginatedResponse[T]`）；路由以 `response_model` 声明返回类型（`model_dump` 禁止；错误信封仅由 `app/core/exceptions.py` 的 `error(...)` 产生）。

每条响应回传 `X-Request-Id`，与 `request_logs.request_id` 一一对应。

> 另有根级 `GET /health` 健康检查（无 `/api/v1` 前缀），同样返回统一信封。

### 1.2 错误码

**通用码**（已有对应场景时优先复用，不新增）：

| 码 | HTTP | 说明 |
| --- | --- | --- |
| 1001 | 400 | 参数格式错误（类型 / 长度 / 范围） |
| 1002 | 400 | 缺失必填参数 |
| 2001 | 401 | 未登录 |
| 2002 | 401 | 凭证已过期（会话过期） |
| 2003 | 403 | 无权限（角色不满足，或资源级越权） |
| 2004 | 401 | 凭证无效（Token / 验证码错误） |
| 3001 | 404 | 资源不存在 |
| 3002 | 409 | 状态冲突 |
| 3003 | 409 | 资源重复（重复报名 / 重复申请 / 重复引用） |
| 4001 | 429 | 发送过频（验证码重发 / 提交冷却） |
| 4002 | 429 | 触发限流（登录超次 / 并发上限 / 冷却） |
| 5000 | 500 | 内部错误（不暴露详情） |
| 5001 | 502 / 503 | 上游服务失败（对象存储 / 沙箱链路）；配置已提交但 Redis 未确认同步时返回 503，可重试同一组设置 |

**模块专属码**：

| 码 | HTTP | 模块 | 说明 |
| --- | --- | --- | --- |
| 2005 `REGISTER_DISABLED` | 403 | users | 站点未开放注册（校验先于验证码消费） |
| 3004 `ORG_LAST_ADMIN` | 409 | orgs | 组织最后一名管理员不可撤销 / 移出 |
| 3005 `ORG_LAST_MEMBER` | 409 | orgs | 组织最后一名成员不可移出 |

新增模块专属码写在对应模块「错误码」节，`UPPER_SNAKE_CASE` 命名并标注 HTTP 与触发场景；代码中引用常量，不写死数字。

### 1.3 分页

- 列表统一 `?page=1&page_size=20`（`page ≥ 1`，`page_size ≤ 100`）
- 返回 `{ items, total, page, page_size }`
- 三张日志表深分页采用「延迟关联 + id 决胜列」（见 12.4）

### 1.4 端口（Protocol）命名与归属

端口是**消费方拥有**的跨上下文契约，只描述调用方需要的动作；不承载实现，不出现 ORM、SQL、HTTP、Redis、DB Session。

- **命名**：协议统一 `PascalCase + Port` 结尾，例如 `SubmissionDispatchPort`。
  - 禁止用 `Dispatcher / Creator / Submitter / Manager` 作为协议后缀；这些词只允许出现在实现类名上（如 `GatewaySubmissionDispatcher`）。
  - 策略协议用 `Policy` 后缀，不叫 Port：`ResourcePolicy` / `ScopePolicy`。
- **方法**：动词开头，不再带 `Port`；例如 `dispatch` / `create` / `build_detail` / `get_detail` / `list_*` / `has_*` / `attach_*`。
- **归属**：
  - `app/access/ports.py`：授权内核 Subject 端口（`GlobalRolePort` / `TeamRolePort` / `OrgRolePort`），由 `services/roles.py::RoleService` 实现；
  - `app/services/ports.py`：应用服务跨上下文协作端口；由对应 Service/Dispatcher 实现；
  - 业务服务只能 `from app.access import ...` 使用授权公共 API，只能从 `app.access.ports` 取角色端口，不 import access 内部模块。
- **装配**：端口实现一律在 `app/api/deps.py` 组装注入；业务方法体不得自构端口实现。

| 端口 | 定义位置 | 实现 | 典型消费方 |
| --- | --- | --- | --- |
| `GlobalRolePort` | `app/access/ports.py` | `RoleService` | `Actor` |
| `TeamRolePort` | `app/access/ports.py` | `RoleService` | `Actor`、团队/比赛/题单/社区 |
| `OrgRolePort` | `app/access/ports.py` | `RoleService` | `Actor`、题目/判题/组织 |
| `SubmissionDispatchPort` | `app/services/ports.py` | `GatewaySubmissionDispatcher` | 比赛/判题 |
| `SubmissionCreatePort` | `app/services/ports.py` | `SubmissionService` | 题单/团队 |
| `SubmissionDetailPort` | `app/services/ports.py` | `SubmissionService` | 比赛 |
| `ContestSubmissionPort` | `app/services/ports.py` | `SubmissionService` | 比赛 |
| `SelfTestPort` | `app/services/ports.py` | `SelfTestService` | 团队 |
| `ProblemDetailPort` | `app/services/ports.py` | `ProblemService` | 题单/比赛/组织 |
| `ProblemVerificationPort` | `app/services/ports.py` | `ProblemService` | 判题 |
| `UserViewPort` | `app/services/ports.py` | `UserService` | 认证 |

---

## 2. 领域模型总览

```
users ─┬─< user_sessions
       ├─< user_roles >─ roles（scope='global' | 'org' → organizations | 'team' → teams）
       ├─< org_members >─ organizations
       ├─< team_members >─ teams（teams.org_id → organizations）
       ├─< problems（owner_id 署名；org_id → organizations / team_id → teams）
       │    · problem_sets（owner_id / team_id）· contests（owner_id / team_id）
       ├─< submissions
       └─< notifications · messages · posts · solutions · plaza_posts · comments · reports

problems ─┬─< problem_tag_relations >─ problem_tags
          ├─< test_cases
          ├─< problem_verifications
          ├─1 problem_counters
          ├─< problem_set_items >─ problem_sets
          ├─< contest_problems >─ contests
          ├─< solutions（评论经 comments.target_type='solution' 挂接）
          └─< submissions ─< submission_test_case_results

contests ─┬─< contest_problems · contest_registrations · contest_rankings · contest_board_snapshots
          └─< submissions
```

> `─<` 一对多，`>─` 多对一。Redis 只放短生命周期数据，Key 清单见 `operations.md`。

表清单：`users` `user_sessions` `roles` `user_roles` `organizations` `org_members` `teams` `team_members` `team_member_applications` `problems` `problem_counters` `problem_tags` `problem_tag_relations` `test_cases` `problem_verifications` `problem_sets` `problem_set_items` `contests` `contest_problems` `contest_registrations` `contest_rankings` `contest_board_snapshots` `submissions` `submission_test_case_results` `solutions` `plaza_posts` `comments` `reports` `notifications` `messages` `conversations` `conversation_members` `inbox_settings` `user_blocks` `system_events` `system_receipts` `posts`* `system_configs` `request_logs` `login_logs` `exception_logs`

> `*` 规划中，仅建模型未实现端点。

---

## 3. 跨域规则

跨模块通用的三条规则只在此处定义，各模块章节不再重述。

### 3.1 所有权模型

权限按**资源归属**三分判定，与「谁创建」解耦：

| 资源 | 归属 | 管理权判定 |
| --- | --- | --- |
| 全站题目 / 题单 / 比赛 | `org_id` 为空 | `admin` 管全站；其余用户仅管**本人创建**（`owner_id`） |
| 组织题库题目 | `org_id` 非空 | 组织成员**全员读写**（含他人题与全组织草稿）；`owner_id` 仅为署名、无权限语义；非组织成员（含团队成员 / 团队管理者）不能从组织题库裸路径访问或新增组织题引用，但可通过已授权容器访问；站点 admin 具组织管理权 |
| 团队题目引用（兼容） | `team_problem_refs`（team_id × problem_id） | 团队角色判定（team_creator ⊇ team_admin）；有效引用授权成员经团队上下文作答，不复制题目。团队题单 / 作业 / 比赛直接编排不新增团队引用 |

- 全站内容创建入口仅 `admin`（`tutor` 已下线，公开内容收归 admin）
- 一个用户的**全局角色恰好一个**（`admin` / `user` 互斥）
- 组织 / 团队角色仅在对应上下文（`scope='org'/'team'` + `object_id`）叠加判定；一个用户可属多个组织 / 团队并持不同角色
- 授权判定默认拒绝：Policy 必须声明支持的动作集合，未声明动作一律 `2003`；列表类可见性由 `ProblemPolicy.visibility_filter` 产出过滤规格，详情与列表共用同一策略口径
- 越权一律 `2003`；资源不存在时同样按不可见处理，不泄漏存在性

`user_roles` 的 `scope` 与静态角色种子对应。global 的 object_id 为空，按 user_id 部分唯一，注册时创建，管理操作原子替换。org / team 必须有 object_id，生成列 org_target / team_target 分别关联 organizations / teams。生成列不接受应用写入。组织是完全互信的出题组，不区分本人和他人的题目管理权。

### 3.2 可见性

**题目**按 `status + visibility` 双重控制，两者正交：

| 类型 | `org_id` | 可用 `visibility` | 题库中心可见 |
| --- | --- | --- | --- |
| 全站题 | 空 | `private` / `public` | 仅 `public` |
| 组织题 | 非空 | `org_visible` | 否（封闭上下文） |

- `status` 表达生命周期（`draft` / `published` / `archived`），`visibility` 表达开放范围；草稿仅管理者可见（组织题草稿对全组织可见可编辑，无个人私稿）
- 题目仅**全站 / 组织**两种，无独立团队题。保留 `team_problem_refs` 中的有效引用（引用即授权，团队侧只读）；团队题单 / 作业 / 比赛可直接使用授权候选，不创建团队范围的隐式授权。题面编辑走题库管理
- 跨可见性分支切换（public ↔ private）以外的改动返回 `1001`
- 题目被题单 / 比赛引用时不物理删除，下线走 `archived`

**题单 / 比赛**：全站 `public` / `private`；团队题单**恒** `team_visible`；预设题单**恒** `org_visible`（无可见性入参）；团队比赛仅在团队空间展示。

### 3.3 编排候选（题单 / 比赛可选题目的唯一口径）

| 容器 | 候选集 |
| --- | --- |
| 全站比赛 | 已发布的全站公开题和私有题，不限创建者，排除组织题。编入比赛不改变题库可见性 |
| 全站题单 | 已发布 ∧ 全站公开；**一律排除**组织题（admin 亦然） |
| 团队题单 / 作业 / 团队比赛 | 已发布 ∧（全站公开 ∪ 合法历史团队引用 ∪ 所属组织中操作者有权使用的题目）；组织题必须属于团队的启用组织且为 org_visible；对未获有效团队引用的新选组织题，操作者须为有效组织成员或站点 admin（另须团队管理权限）。直接编排无需预先引用，不创建团队范围的隐式授权 |
| 预设题单 | 已发布 ∧（本组织组织题 ∪ 全站公开）；**一律排除**他组织题与私有全站题（admin 亦然） |
| 组织题库内 | 不设比赛；预设题单见 §8 |

- 新增编排和候选搜索按同一授权来源池校验。团队题单和比赛保存已有编排时，允许管理者保留或调序本容器内仍属有效所属组织的已发布题目；不因此获得该组织其他题目的发现权限或将已有题目编入其他容器。候选的 `org_only=true` 仅在授权范围内筛选本组织题，先过滤再计数分页（默认 false）。
- 私有题编入题单 / 比赛即视为经该上下文分发：**引用上下文内**（详情 / 交题）放行，**题库裸路径**仍按可见性门控

### 3.4 上下文隔离（限界上下文）

同一资源被多个上下文复用时（题库 / 题单 / 比赛 / 团队），每个上下文有独立路由与独立端点：

- 上下文内所有读写调用**本上下文模块的专属端点**，不跨模块直调（迪米特利斯法则）
- 端点在入口校验归属关系（资源属于该容器），装配与判题链路复用统一实现
- 前端路由与 URL 查询状态封闭在本上下文内，禁止把用户带离当前业务上下文

---

## 4. 用户与认证

### 4.1 `users`

| 字段 | 类型 | 约束/默认 | 说明 |
| --- | --- | --- | --- |
| id | UUID | PK | |
| email | VARCHAR(255) | NOT NULL, UNIQUE | 登录邮箱（统一小写） |
| email_verified | BOOLEAN | NOT NULL DEFAULT false | 注册邮箱已验证 |
| password | VARCHAR(255) | NOT NULL | bcrypt 哈希（新密码含 NFC 版本标记），不存明文 |
| nickname | VARCHAR(64) | NOT NULL | |
| avatar_url | VARCHAR(512) | NULL | 站内完整文件 URL（`/api/v1/files/users/{uid}/avatar/{uuid}`）或可信外链 |
| signature | VARCHAR(255) | NULL | |
| affiliation | VARCHAR(80) | NULL | 用户自填学校 / 机构，非 OJ 组织成员关系 |
| theme | VARCHAR(32) | NOT NULL DEFAULT 'light' | 主题偏好 |
| editor_font_size | INT | NOT NULL DEFAULT 14 | 编辑器字号（11–24） |
| editor_font_family | VARCHAR(32) | NOT NULL DEFAULT 'jetbrains-mono' | 编辑器字体（白名单见前端 constants/editorFonts） |
| editor_theme | VARCHAR(32) | NOT NULL DEFAULT 'default' | 编辑器主题（白名单：default / github / vscode / material / xcode / duotone；明暗套件随站点主题自动切换） |
| status | VARCHAR(16) | NOT NULL DEFAULT 'active' | `active` / `frozen` / `banned` / `deleted` |
| frozen_until | TIMESTAMPTZ | NULL | 非空 = 短时冻结（到期自动恢复 active）；NULL = 人工冻结 |
| last_login_at | TIMESTAMPTZ | NULL | |
| created_at / updated_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

索引：UNIQUE(`email`)、INDEX(`status`)

### 4.2 `user_sessions`

| 字段 | 类型 | 约束/默认 | 说明 |
| --- | --- | --- | --- |
| id | UUID | PK | |
| user_id | UUID | NOT NULL, FK → users.id | |
| token | VARCHAR(64) | NOT NULL, UNIQUE | 会话 Token（哈希存储） |
| device_info | VARCHAR(255) | NULL | 设备标识（`Chrome · Windows` 形式） |
| ip_address | INET | NULL | |
| user_agent | TEXT | NULL | |
| expires_at | TIMESTAMPTZ | NOT NULL | |
| revoked_at | TIMESTAMPTZ | NULL | 非空即已撤销 |
| last_active_at | TIMESTAMPTZ | NULL | |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

索引：INDEX(`user_id`, `expires_at`, `revoked_at`)

### 4.2.1 `user_follows`

用户关注关系（纯关系信号，不参与权限判定）。

| 字段 | 类型 | 约束/默认 | 说明 |
| --- | --- | --- | --- |
| follower_id | UUID | PK（复合）, FK → users.id（ON DELETE CASCADE） | 关注发起人 |
| followee_id | UUID | PK（复合）, FK → users.id（ON DELETE CASCADE） | 被关注人 |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | 关注时间 |

约束：PRIMARY KEY(`follower_id`, `followee_id`)、CHECK(`follower_id <> followee_id`)。

索引：INDEX(`follower_id`, `created_at`)、INDEX(`followee_id`, `created_at`)、
`users.nickname` GIN `gin_trgm_ops`（用户昵称模糊搜索）。

### 4.3 账号状态

| 状态 | 触发 | 恢复 | 登录 |
| --- | --- | --- | --- |
| `active` | 正常 | — | 允许 |
| `frozen` 冻结（短时封禁） | 登录失败超次（15 分钟窗口 5 次）；管理员限时冻结 | `frozen_until` 到期自动恢复；管理员可提前解冻 | 拦截 |
| `banned` 封禁 | 管理员主动封禁 | 仅人工解封 | 拦截 |
| `deleted` 注销 | 用户主动注销 | 不可恢复 | 拒绝 |

> 冻结是短时封禁（不涉及违规定性，到期自动恢复；`frozen_until` 为空的历史行仍需人工解冻）；封禁是管理员主动行为，仅人工解封。

### 4.4 邮箱规则与验证码

- **格式**（所有收邮箱入口统一校验，非法 `1001`）：总长 ≤254；local ≤64 且为点分 atom；domain ≥2 标签、每标签 1–63 位；TLD 2–63 位字母；拒绝 IP 字面量、引号地址、空白 / 控制字符 / 非 ASCII
- 大小写不敏感：去空白后统一小写（用于校验、查重、落库、Redis key、登录查询）
- **验证码存 Redis 不落库**：`email:code:<email>:<purpose>`（验证码 + 错误计数）、`email:resend:<email>:<purpose>`（重发间隔）；一次使用，校验通过即删；策略（有效期 / 重发间隔 / 最大尝试）见 `admin` 的 `auth_email` 配置域

### 4.5 数据所有权

- 只能读写本人资料与会话：SQL 必须带 `WHERE user_id = ?`
- 注销为软注销：`status='deleted'`，`email` 替换为脱敏值（`u<id>@invalid.local`）释放邮箱并保持唯一
- 会话撤销仅本人可执行；返回用户对象必须排除 `password`
- `affiliation` 仅本人通过 `PUT /users/me` 修改。值去掉首尾空白后至多 80 字符、为单行纯文本；省略字段保持原值，空白或 `null` 清除。填写后在 `GET /users/{id}` 的公开个人主页输出，不改变组织成员身份或权限。
- 公开社交字段（昵称 / 头像 / 签名 / 关注时间）与关注、粉丝列表是显式公开数据，不适用上述本人所有权约束；但**不得**返回邮箱、账号状态、登录信息或编辑器偏好
- 对外个人主页（`/users/{id}`）可公开展示：公开社交字段、关注 / 粉丝计数、做题活跃聚合（每日提交 / 通过数）以及该用户的公开题解 / 广场内容；做题明细、错题本、参赛记录、具体提交内容仍属私有，不得输出

### 4.6 端点

| 方法 | 路径 | 权限 | 说明 | 关键入参 |
| --- | --- | --- | --- | --- |
| POST | /auth/email-code | public | 发送验证码 | email, purpose |
| POST | /auth/register | public | 注册 | email, code, password, nickname |
| POST | /auth/login | public | 登录 | email, password |
| POST | /auth/logout | auth | 登出 | - |
| POST | /auth/reset-password | public | 重置密码 | email, code, new_password |
| POST | /auth/change-password | auth | 修改密码 | old_password, new_password |
| POST | /auth/change-email | auth | 换绑邮箱 | new_email, code |
| GET | /users/me | auth | 当前用户 | - |
| GET | /users/me/stats | auth | 个人做题统计（历史汇总 + 近一年每日提交/通过；排除验题，按 Asia/Shanghai 切日） | - |
| GET | /users/me/problems/{problem_id} | auth（仅本人提交过或已加入错题本） | 个人中心题目详情要求本人有有效交互记录且当前可练习，否则 404。仅团队引用授权时隐藏题解入口 | - |
| POST | /users/me/problems/{problem_id}/run-code | auth | 同上，language、code、input，自测不落库，失权 3001 | - |
| POST | /users/me/problems/{problem_id}/submissions | auth | 同上，language、code，固定个人练习，失权 3001 | - |
| PUT | /users/me | auth | 更新资料（昵称 / 签名 / 学校或机构 / 主题 / 编辑器偏好 / `avatar_url` 完整 URL，不接受裸 oss_id） | 见 §4.1 |
| DELETE | /users/me | auth | 注销（软注销，需密码） | password |
| GET | /users/me/sessions | auth | 会话列表（带 `current` / `online`——5 分钟活跃窗口） | - |
| DELETE | /users/me/sessions/{sid} | owner | 注销指定会话 | - |
| DELETE | /users/me/sessions | auth | 下线其他设备（**物理删除**除当前外全部会话行 + 清缓存） | - |
| GET | /users/search | auth | 按昵称模糊搜索可见用户（最多 20 条；只返回公开社交字段，不返回邮箱；限频 4002） | keyword |
| GET | /users/{id}/following | public | 某用户关注的人（分页，按关注时间倒序；只展示 active / frozen 账号） | page, page_size, keyword |
| GET | /users/{id}/followers | public | 某用户的粉丝（分页，按关注时间倒序；只展示 active / frozen 账号） | page, page_size, keyword |
| POST | /users/{id}/follow | auth | 关注用户（幂等）；自关注 1001、目标不可见 3001、超上限 3002、频控 4002 | - |
| DELETE | /users/{id}/follow | auth | 取消关注（幂等；目标封禁 / 注销后仍可清理关系） | - |
| GET | /users/{id} | public | 对外个人主页资料（昵称 / 头像 / 签名 / 学校或机构 / 注册时间 / 关注·粉丝计数 / viewer 关系；目标不可见 404） | - |
| GET | /users/{id}/activity | public | 对外个人主页题海星图（每日提交 / 通过聚合；目标不可见 404） | - |
| GET | /users/{id}/solutions | public | 该用户公开题解（仅 published 且题目全站公开可见，分页） | page, page_size |
| GET | /users/{id}/plaza-posts | public | 该用户已发布的广场内容（分页） | page, page_size |

### 4.7 关键行为

1. **注册**：`email-code`（purpose=register）→ `register` 通过后建用户（`email_verified=true`），验证码删除。`site.register_enabled=false` 返回 `2005` 且不消耗验证码；`email.verify_enabled=false` 时免验证码。
2. **登录**：校验密码 + 写 `user_sessions` + Redis 热点（缓存不可用时降级查库）；失败超次触发短时冻结（同时清零失败计数）。
   **密码规则**：新密码（注册、重置、改密及管理员初始化）先做 Unicode NFC 规范化，之后至少 6 个 Unicode 码点且 UTF-8 字节 ≤72（bcrypt 上限）。接受中文，不做 NFKC 或其他字符转换。新哈希使用 `$nfc$` 版本前缀（含 bcrypt 共 65 字符）；未标记的历史 bcrypt 哈希仍按原文字节验证，不自动重哈希。
   **会话撤销**：修改密码保留当前会话、撤销其他设备会话；重置密码撤销全部会话；均清理 Redis 热点与节流缓存。
3. **同设备去重**：同 `user_id + device_info` 的旧有效会话在新登录时失效（revoked + 清缓存）。顺序为**先建新会话、后清理同设备旧会话（排除新 token）**——并发登录下收敛为一设备一会话；UA 无法识别的会话不参与去重。
4. **会话活跃回写**：账号认证成功后，以 Redis `session:active:<token_hash>` 节流（30 秒），独立回写 `last_active_at`；写入失败释放本次标记，下一次请求可重试。个人设备与管理面板均按最近 5 分钟的活跃记录判在线（精度受 30 秒节流影响），不是实时连接数。
5. **关注（社交）**：
   - 关注仅在私信中用于收信偏好和首次发送限制：不授予任何题目 / 题单 / 比赛 / 团队 / 提交详情权限，不触发站内通知，不生成动态流。
   - 关注 / 取关均幂等；单用户关注上限 1000（`3002`）；自关注 `1001`；目标 `banned` / `deleted` 按 `3001` 处理且不出现在列表与计数中。
   - 关注、粉丝列表与计数只统计 `active` / `frozen` 账号；账号封禁 / 注销后关系行保留但隐藏，恢复后重新出现。
   - 用户搜索仅登录可用，按昵称模糊匹配（不按邮箱），结果不返回邮箱与账号状态；固定窗口频控超限 `4002`。

---

## 5. 组织

> 组织是多机构共用一个 OJ 的租户单元：admin 建组织并任命组织管理员；组织管理员拉人、建团队、维护组织题库。团队挂在组织下。

### 5.1 `organizations`

| 字段 | 类型 | 约束/默认 | 说明 |
| --- | --- | --- | --- |
| id | UUID | PK | |
| name | VARCHAR(64) | NOT NULL, UNIQUE | 全站唯一 |
| description | TEXT | NULL | |
| avatar_url | VARCHAR(512) | NULL | 站内完整 URL 或可信外链 |
| status | VARCHAR(16) | NOT NULL DEFAULT 'active' | `active` / `disbanded` |
| created_by | UUID | NOT NULL, FK → users.id | 创建操作人（admin），仅审计署名 |
| disbanded_at | TIMESTAMPTZ | NULL | |
| created_at / updated_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

索引：UNIQUE(`name`)、INDEX(`status`)

### 5.2 `org_members`

| 字段 | 类型 | 约束/默认 | 说明 |
| --- | --- | --- | --- |
| id | UUID | PK | |
| org_id | UUID | NOT NULL, FK → organizations.id | |
| user_id | UUID | NOT NULL, FK → users.id | |
| status | VARCHAR(16) | NOT NULL DEFAULT 'active' | `active` / `removed` |
| added_by | UUID | NULL, FK → users.id | 拉人操作人 |
| joined_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | |
| left_at | TIMESTAMPTZ | NULL | |
| note | VARCHAR(64) | NULL | 成员备注（本人可备注自己，org_admin 可备注任意成员），无权限语义 |

索引：PARTIAL UNIQUE(`org_id`, `user_id`) WHERE `status='active'`、INDEX(`user_id`)

### 5.3 组织角色（`user_roles`，`scope='org'`）

| code | 说明 |
| --- | --- |
| `org_admin` | 成员管理（拉人 / 移出 / 授予·撤销 org_admin）、组织信息、组织内建团队 |
| `org_member` | 组织题库全量读写（创建 / 编辑 / 验题 / 发布 / 归档 / 交题 / 自测） |

- `org_admin` ⊇ `org_member`；站点 admin 视同拥有全部组织管理权
- 被移出 / 组织解散时同步删除授权

### 5.4 组织题库

- **组织是内容所有者**：管理权按成员资格判定，`problems.owner_id` 仅署名
- 全员读写含草稿：无个人私稿，草稿箱视图即全组织草稿
- 封闭上下文：仅组织成员与站点 admin 可访问；团队管理者若不属于该组织，同样不可见、不可引用
- 组织题不进题库中心、不得编入全站题单 / 公开比赛；跨组织不互通
- **预设题单**：组织成员共享模板，恒 `org_visible`；`org_admin` 管理；只收本组织组织题 + 全站公开题；供组织下团队一键导入，不承接交题 / 排行榜 / 提交记录（见 §8）
- 管理动作（题面 / 测试点 / 验题 / 发布 / 归档）**复用 `/problems/{id}/...` 统一端点**，权限门按归属扩展（见 §3.1）；不为组织题库另建一套管理端点
- 解散为软解散：`status='disbanded'`，清理 org 授权与成员状态，题库题目归档，**名下团队级联软解散**

### 5.5 端点

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| POST | /orgs | admin | 创建组织（创建者不加入组织，仅记录 created_by；可任命初始 org_admin） |
| GET | /orgs/mine | auth | 我加入的组织（带 my_role / 成员数 / 团队数） |
| GET | /orgs/{id} | org 角色 | 组织详情（非成员 2003） |
| PUT | /orgs/{id} | org_admin | 编辑组织信息 |
| DELETE | /orgs/{id} | admin | 解散组织（软解散 + 级联） |
| GET | /orgs/{id}/problem-sets | org 角色 | 预设题单列表（组织成员可见；已下线仅 org_admin 视图） |
| POST | /orgs/{id}/problem-sets | org_admin | 创建预设题单（恒 `org_visible`） |
| GET/PUT | /orgs/{id}/problem-sets/{sid} | org 角色 / org_admin | 详情 / 编辑元信息 |
| PUT | /orgs/{id}/problem-sets/{sid}/items | org_admin | 编排（候选见 §3.3；重复 3003） |
| POST | /orgs/{id}/problem-sets/{sid}/archive | org_admin | 下线（软归档） |
| GET | /orgs/{id}/members | org 角色 | 成员列表（昵称模糊） |
| GET | /orgs/{id}/member-candidates | org_admin / admin | 按邮箱**精确**查找可添加成员（带 `is_member`；不提供模糊搜索） |
| POST | /orgs/{id}/members | org_admin | 添加成员（可批量，已在册跳过） |
| DELETE | /orgs/{id}/members/{uid} | org_admin | 移出（最后一名 admin 3004 / 最后一名成员 3005） |
| PUT | /orgs/{id}/members/{uid}/admin | org_admin / admin | 授予 / 撤销组织管理员（不可撤销自己，2003） |
| PUT | /orgs/{id}/members/{uid}/note | 本人或 org_admin | 成员备注（≤64 字符，空串清除） |
| POST | /orgs/{id}/teams | org_admin | 创建团队（`org_id` 固定为本组织，创建者自动 team_creator） |
| GET | /orgs/{id}/teams | org 角色 | 组织名下团队列表 |
| GET | /orgs/{id}/problems | org 角色 | 组织题库列表（缺省 published；`status=draft` 为全组织草稿视图；归档不返回；带 `needs_reverification`） |
| POST | /orgs/{id}/problems | org_member | 组织题库建题（`visibility` 恒 `org_visible`） |
| GET | /orgs/{id}/problems/{pid} | org 角色 | 组织题目详情（组织上下文统一入口；返回完整 `ProblemDetail`，含 `can_manage` / 样例 / 标签 / 官方题解，编辑页据此判定权限） |

**管理端**：`GET /admin/orgs`（全量含已解散）、`GET /admin/orgs/{id}`、`GET /admin/orgs/{id}/members`、`PUT /admin/teams/{id}/org`（存量团队指派组织，迁移用）。

### 5.6 错误码

`3004` 最后一名管理员；`3005` 最后一名成员；`3001` 组织不存在；`3003` 组织名重复 / 重复添加成员；`2003` 非管理员执行管理操作 / 非成员访问 / 撤销自己；`1001` 参数错误。

---

## 6. 团队

> 团队挂在组织下（`teams.org_id`）。**创建入口为 `POST /orgs/{org_id}/teams`（org_admin 门）**，全局 `POST /teams` 已移除。

### 6.1 `teams`

| 字段 | 类型 | 约束/默认 | 说明 |
| --- | --- | --- | --- |
| id | UUID | PK | |
| name | VARCHAR(64) | NOT NULL | |
| description | TEXT | NULL | |
| avatar_url | VARCHAR(512) | NULL | 站内完整 URL 或可信外链 |
| creator_id | UUID | NOT NULL, FK → users.id | 自动成为 team_creator |
| status | VARCHAR(16) | NOT NULL DEFAULT 'active' | `active` / `disbanded` |
| visibility | VARCHAR(16) | NOT NULL DEFAULT 'private' | `public`（团队中心可见、可直接申请）/ `private`（仅凭邀请链接申请） |
| org_id | UUID | NULL, FK → organizations.id | 新建必填；存量可空，由 admin 指派后方可使用所属组织题目 |
| disbanded_at | TIMESTAMPTZ | NULL | |
| created_at / updated_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

索引：INDEX(`creator_id`)、INDEX(`status`)、INDEX(`visibility`, `status`)

> 团队列表 / 摘要及详情中的 `member_count`、`my_role` 表示成员数及本人角色（非成员角色为 null）；`pending_application_count` 仅向当前在册团队创建者与管理员返回真实待审数，其余为 0，通知已读不改变申请状态（信箱契约）。

### 6.2 `team_members` / `team_member_applications`

`team_members`：`team_id` / `user_id` / `status`（`active` / `exited` / `kicked`）/ `joined_at` / `left_at` / `note`（≤64 字符，本人或团队管理者可写）。索引：PARTIAL UNIQUE(`team_id`,`user_id`) WHERE `status='active'`、INDEX(`user_id`)。

`team_member_applications`：`team_id` / `user_id` / `invite_token`（记录来源）/ `status`（`pending` / `approved` / `rejected`）/ `applied_at` / `reviewed_by` / `reviewed_at`。索引：PARTIAL UNIQUE(`team_id`,`user_id`) WHERE `status='pending'`、INDEX(`user_id`,`status`)。

> 成员表只记身份；团队角色在 `user_roles`（`scope='team'`、`object_id=team_id`）中查询。

### 6.3 团队角色

`team_creator`（创建时自动授权，⊇ team_admin，额外含「分配管理员」）/ `team_admin` / `team_member`（审批通过时授权）。退出 / 踢出 / 解散时同步删授权。

### 6.4 团队空间（题目 / 题单 / 比赛）

团队空间用**独立端点**（`/teams/{team_id}/...`），与公开上下文互相隔离。

- **历史团队题目引用与兼容接口**：前台不再提供独立团队题库列表和引用页；已有引用仍可使用，相关后端接口保留。`POST /teams/{team_id}/problems/references` 在 `team_problem_refs` 落 `(team_id, problem_id)` 引用关系，**不复制**题面 / 测试点 / 标签；题目本身仍是全站 / 组织真实题（团队不产生独立题目）。来源池 = 有权使用的本组织题 ∪ 全站公开题，均须已发布；新增组织题引用须具有效组织成员权限（站点 admin 同权），团队角色本身不授予组织题的新增引用资格。同一团队同源唯一（重复 3003）。**引用即授权**：团队成员可经团队上下文读题 / 交题 / 自测（绕过组织题的组织成员校验）；题面编辑走题库管理。团队统计（团队 × 成员 × 题）独立累计于 `team_user_problem_stats`。**批量引用**：`POST /teams/{team_id}/problems/references/batch`（一次 1~50 题；逐题校验、部分成功照常落库，失败项逐题随响应返回，批内重复 id 去重）
- **团队题单**：团队管理者直接创建，恒 `team_visible`（无可见性入参）；编排候选见 §3.3。详情的当前页可访问题目额外返回 `submission_count`（提交次数）、`accepted_count`（AC 次数，同一用户重复通过不去重），无符合记录时返回 0/0、不可访问的历史题返回 null/null。全站及组织题单这两个字段为 null，不执行团队统计。**排行榜**（团队成员可见）与**提交记录**（仅团队管理者可见）共用上述次数统计口径，三者均限定为：题单内题目 × 当前在册成员 × 本团队来源的练习提交，排除比赛、作业与验题提交；排行榜按用户总分排行（排名 / 用户 / 总分 + 各题最高分，题号 1..N 随题目数量递增），成员按 `page/page_size` 分页；各题最高分为与 `problems` 顺序对齐的分数数组（不重复题目 id），不返回代码 / 提交明细；提交详情同权限（管理者可看代码与逐测试点）。
- **组织模板导入**：`POST /teams/{tid}/problem-sets/import`（团队管理者 + 来源组织管理员双门）；目标团队必须归属来源组织（跨组织不互通）；同团队同来源题单只导入一次（3003）；导入为**快照复制**（该一键导入接口保留建立 `team_problem_refs` 后生成团队题单条目的行为，区别于直接选题编排及布置作业），团队题单落 `source_org_id` / `source_set_id` 并在列表 / 详情标注来源组织。源题单须 active，题目须全部仍可引用，否则整体回退（1001）不落任何团队题单。
- **团队比赛**：`contest_type='team'`，创建 / 编排走团队端点；报名叠加团队成员校验
- **隔离**：组织题不得编入全站题单 / 公开比赛；全站题目仍按自身公开、私有等属性执行全站编排规则；团队题单 / 比赛不出现在公开中心。

### 6.5 端点

**团队与成员**：

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | /teams | public / auth | 团队中心：仅 public + active；`mine=true`（须登录）改为本人在册团队。成员展示与访问均要求团队启用、用户在册且有有效团队角色（残留角色不产生 my_role） |
| GET | /teams/mine | auth | 我的团队列表 |
| GET | /teams/{id} | auth（成员） | 团队详情（非成员 2003，前端提供申请出口） |
| PUT | /teams/{id} | team_creator / team_admin | 编辑信息（名称 / 简介 / 头像 / 可见性，切换即时生效） |
| GET | /teams/{id}/members | team 角色 | 成员列表 |
| POST | /teams/{id}/invites | team_creator / team_admin | 生成邀请链接（Redis） |
| GET | /teams/invites/{token} | public | 解析邀请链接 |
| POST | /teams/{id}/applications | auth | 提交申请（private 团队无 token 返回 2003；成功后同事务通知当前在册团队创建者和管理员） |
| GET | /teams/{id}/applications | team_creator / team_admin | 申请列表 |
| POST | /teams/{id}/applications/{aid}/review | team_creator / team_admin | 审批（通过写 team_member 授权，通过或拒绝均通知申请人） |
| PUT | /teams/{id}/members/{uid}/admin | 仅创建者或 admin | 分配 / 取消团队管理员 |
| PUT | /teams/{id}/members/{uid}/note | 本人或团队管理者 | 成员备注 |
| DELETE | /teams/{id}/members/{uid} | team_creator / team_admin | 踢出（不可移除创建者，不可移除自己——自退走 exit） |
| POST | /teams/{id}/exit | auth（成员） | 主动退出 |
| DELETE | /teams/{id} | 仅创建者或 admin | 解散（admin 兜底代解散） |

**团队空间**：

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | /teams/{tid}/problems/arrangeable/{pid} | 团队管理者 | 只读选题预览；使用与搜索、写入一致的来源池，可传 contest_id 校验该比赛中已编排的题目。 |
| GET | /teams/{tid}/problems | team 角色 | 兼容的团队题目引用列表（该团队引用的真实题，已发布；带 `needs_reverification` / 计数） |
| POST | /teams/{tid}/problems/references | 管理者 | 引用题进团队（不可见题目与不存在统一 3001、可见但不符资格时按原因拒绝、二次引用 3003） |
| POST | /teams/{tid}/problems/references/batch | 管理者 | 批量引用（1~50 题；部分成功，返回 `referenced` + `failed`） |
| GET | /teams/{tid}/problems/referenceable | 管理者 | 兼容引用接口的候选搜索（已发布 +（有权使用的本组织题 ∪ 全站公开）+ 未被本团队引用） |
| GET | /teams/{tid}/problems/arrangeable | 管理者 | 编排候选（见 §3.3，支持 org_only 筛选） |
| GET | /teams/{tid}/problems/{pid} | team 角色 | 团队题目详情（须已被该团队引用；内容即真实题） |
| POST | /teams/{tid}/problems/{pid}/submissions | team 角色 | 团队内交题（`practice`） |
| POST | /teams/{tid}/problems/{pid}/run-code | team 角色 | 团队内自测 |
| GET/POST/PUT | /teams/{tid}/problem-sets* | team 角色 / 管理者 | 题单列表 / 详情 / 创建 / 编排 / 下线 / 题单内题目 / 交题 / 自测 / 排行榜（成员）/ 提交记录与详情（管理者） |
| POST | /teams/{tid}/problem-sets/import | 团队管理者 + 来源组织管理员 | 从预设题单一键导入（同组织；同源仅一次；整体回退） |
| GET/POST/PUT | /teams/{tid}/contests* | team 角色 / 管理者 | 比赛列表 / 详情 / 创建 / 编辑 / 报名 / 题目 / 交题 / 榜单 / 提交记录 / 解冻 / 公告 / 延迟开赛 / 延时 / 封榜时间 / 滚榜 |

> 团队题目与团队题单 / 比赛的详情、交题、自测**必须**走团队端点；团队比赛以 `/teams/:teamId/contests/:cid` 系列前端路由呈现，内部导航不跳出团队前缀。团队侧题面编辑入口 `PUT /teams/{tid}/problems/{pid}/statement` 返回 2003（团队侧只读，题目即真实题，编辑 / 发布 / 归档走题库管理）。全站 `GET /contests/{id}` 与 `GET /contests/{id}/board?reveal=true` 对团队成员及全局 admin 放行（供 admin 只读浏览真实榜）；团队前缀端点仍按团队角色门执行。

**管理端（只读 + 代解散）**：`GET /admin/teams`（全量含已解散，`keyword` 按团队名、`org_name` 按所属组织名模糊搜索，均可与 `status` 组合；列表项含 `creator_id` 和 `creator_nickname`）、`GET /admin/teams/{id}`、`/members`、`/problems`、`/problem-sets`、`/contests`（只读浏览）、`POST /admin/teams/{id}/disband`（治理逃生门）。

### 6.6 错误码

`3001` 团队 / 邀请链接 / 题目不存在；`2003` 越权管理 / 非成员访问 / 私有团队无 token 申请；`3003` 重复申请 / 二次引用 / 编排重复；`3002` 邀请过期 / 团队已解散；`1001` 编排含不可见题目 / 可见性非法。

---

### 6.7 团队作业

团队管理者独立编排作业。发布时复制题目 ID 和顺序、当前在册成员 ID（含教练），题面和测试数据仍使用当前题目。之后加入的成员不自动纳入，退队成员不能进入，管理视图只显示仍在册的作业成员。团队解散后停止团队端访问，站点管理员仍可通过 §12.3 只读查看。

创建时以下两种来源必须且只能选一种，均不创建团队题单或新增团队题库引用。旧创建参数 `set_id` 不再接受。

- `problem_ids` 按传入顺序保存 1–200 个不重复的题目 ID，新增候选与团队题单编排一致（见 §3.3）：已发布的全站公开题、合法团队引用或操作者有权使用的所属启用组织题。无需先引用到团队，不创建新的团队引用。
- `org_set_id` 选择本团队所属组织的启用中非空预设题单。须同时具有该组织管理权限，按题单顺序选择已发布的本组织题或全站公开题，不要求先建立团队引用，也不自动授予团队裸题权限。题单可重复用于不同作业，后续编排不改变既有作业。跨组织、团队题单、已下线题单返回 3001，题目不可用或空题单返回 3002。

- `homeworks` 保存 id、team_id、creator_id、set_id、title、instructions、starts_at、due_at、allow_late、show_editorial、created_at。响应中的 set_id 为来源组织题单 ID，自主组题为 null，历史作业保留原来源 ID。
- `homework_problems` 主键 (homework_id, problem_id)，position 从 0 开始。
- `homework_members` 主键 (homework_id, user_id)。

下表路径以 `/teams/{tid}/homeworks` 为根，列表和提交记录接受 page、page_size（默认 1、20，上限 100）；列表另接受 keyword 按作业名称模糊匹配，成员提交记录另接受 problem_id、language、status 精确过滤，作业提交记录另接受 keyword 按提交人昵称模糊匹配。

| 方法 | 相对路径 | 规则 |
| --- | --- | --- |
| GET | 根 | 管理者查看全部，成员查看分配给本人的作业，按发布时间倒序 |
| POST | 根 | 管理者发布，传上述来源之一、title（1–128 字）、instructions（至多 4000 字）、starts_at（省略或 null 立即开始）、due_at（晚于当前及开始时间）、allow_late 和 show_editorial（默认 false）。时间须含时区 |
| GET | /{hid} | problems、members、member_count、can_manage、can_submit、submissions_scope、server_now。members 只含本人进度，未分配则为空；member_count 为仍在册的作业成员数，仅管理者可见，其他人返回 null。开始前仅管理者可见题目 |
| GET | /{hid}/members | 仅团队管理者可查成员成绩。总分降序，同分并列（1、1、3），同分按昵称、用户 ID 升序。keyword 按昵称模糊匹配并保留原排名，page、page_size 默认 1、20，最大每页 100。返回 items、total、page、page_size，每项含 rank、user_id、nickname、scores、solved、late，未提交者以零分纳入分页 |
| GET | /{hid}/problems/{pid} | 校验作业归属、成员与题目。show_editorial 控制截止前作业页题解入口，其他入口仍遵循题目原权限 |
| POST | /{hid}/problems/{pid}/run-code | 作业内自测，同团队题单自测 |
| POST | /{hid}/problems/{pid}/submissions | language、code。仅名单内成员，时间窗 [starts_at, due_at)，允许补交时截止后标记 is_late。未开放或禁止补交返回 3002，题目不可见返回 3001 |
| GET | /{hid}/members/{uid}/submissions | 本人或团队管理者，按提交时间倒序，返回用时与内存 |
| GET | /{hid}/submissions | 作业提交记录（含提交人，支持 keyword 按昵称模糊匹配）：管理者随时可看，本作业成员在截止后可看 |
| GET | /{hid}/submissions/{sid} | 本人或团队管理者查看本作业提交详情与逐点结果；截止后本作业成员均可查看；截止前他人的详情与不存在的记录都返回 3001 |

成绩仅聚合本次作业提交。scores 按题取最高分，solved 记录至少一次 AC 的题目，late 表示有补交记录。每题满分 100，总分为最高分之和。允许的补交参与成绩。作业计入个人做题、题目与团队统计，团队题单排行和提交记录只统计本团队来源的 practice。截止前，无团队管理权的成员不能查阅其他成员的作业列表（2003）或详情（3001）；截止后本作业成员可查看全员提交记录与详情。普通题目管理者不能通过题目管理入口查看作业代码或赛前测试，站点管理员可通过后台查看。

## 7. 题库

### 7.1 `problems`

| 字段 | 类型 | 约束/默认 | 说明 |
| --- | --- | --- | --- |
| id | UUID | PK | |
| title | VARCHAR(255) | NOT NULL | |
| background | TEXT | NOT NULL DEFAULT '无' | 题目背景（Markdown + sanitized HTML 子集，**必填**） |
| description | TEXT | NOT NULL | 题面（Markdown + sanitized HTML 子集） |
| input_description | TEXT | NULL | 输入说明（Markdown + sanitized HTML 子集） |
| output_description | TEXT | NULL | 输出说明（同上） |
| note | TEXT | NULL | 题面说明（Markdown + sanitized HTML 子集；PUT 空串 = 清空） |
| solution | TEXT | NULL | 官方题解（Markdown + sanitized HTML 子集，仅管理者可读写） |
| samples | JSONB | NOT NULL DEFAULT '[]' | 展示样例 `[{input, output, explanation?}]`（文本，≤10 组、各 ≤64KB；explanation 可含 sanitized HTML）；**不参与判题** |
| samples_updated_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | 重验判定依据 |
| active_case_ids | JSONB | NOT NULL DEFAULT '[]' | 生效测试点 id（判题唯一数据来源） |
| pending_case_ids | JSONB | NULL | 暂存测试点 id；**NULL = 无暂存改动**，数组（含 `'[]'`）= 有改动 |
| spj_oss_id | VARCHAR(512) | NULL | 生效特判程序源码 key（NULL = 非 SPJ 题） |
| pending_spj_oss_id | VARCHAR(512) | NULL | 暂存特判；NULL = 无改动，key = 覆盖，`''` = 暂存移除 |
| case_status | VARCHAR(16) | NOT NULL | `empty` / `to_verify` / `to_reverify` / `verified` / `ok` |
| cases_revision | INT | NOT NULL DEFAULT 0 | 测试点、特判和语言范围变更时递增，防止迟到的 SQLite 验题覆盖新配置 |
| allowed_languages / pending_languages | JSONB | 生效值默认 "default"，暂存值可空 | "default" 为 C++17、Python 3.12、Java 21、PHP 8.3；"sql" 仅 SQLite；自选非空语言数组按配置生效 |
| sqlite_standards / pending_sqlite_standards | JSONB | 可空 | 私有生效、暂存映射，每个点存对象键及 SHA-256 |
| pending_verified | BOOLEAN | NOT NULL DEFAULT false | 暂存集已验待生效（任何新暂存写入即清除） |
| time_limit_ms | INT | NOT NULL DEFAULT 1000 | **系统基准**，按语言比例换算 |
| memory_limit_mb | INT | NOT NULL DEFAULT 256 | **系统基准**，按语言比例换算 |
| difficulty | INT | NULL, CHECK (NULL OR >= 0) | 难度分（手动填写，NULL=未评分） |
| org_id | UUID | NULL, FK → organizations.id | NULL=全站题；非空=组织题（题目二元化，无团队题） |
| owner_id | UUID | NOT NULL, FK → users.id | 创建者（组织题仅署名） |
| visibility | VARCHAR(16) | NOT NULL DEFAULT 'public' | 见 §3.2 |
| status | VARCHAR(16) | NOT NULL DEFAULT 'draft' | `draft` / `published` / `archived` |
| verified_at | TIMESTAMPTZ | NULL | 「已验题」≡ 本字段非空（API 字段派生输出） |
| verified_by | UUID | NULL, FK → users.id | |
| published_at | TIMESTAMPTZ | NULL | |

| created_at / updated_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

CHECK（归属与可见性匹配）：

```sql
CHECK (
  (org_id IS NULL AND visibility IN ('private','public')) OR
  (org_id IS NOT NULL AND visibility = 'org_visible')
)
CHECK (status <> 'published' OR verified_at IS NOT NULL)
```

索引：INDEX(`owner_id`)、INDEX(`org_id`,`status`)、INDEX(`visibility`,`status`)、GIN(`title` gin_trgm_ops)

### 7.2 `problem_counters`

1:1 于 `problems`（PK 即 FK，CASCADE），判题终态 upsert 原子累加，避免高频写打热行。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| problem_id | UUID | PK, FK → problems.id (CASCADE) |
| submission_count | INT | 终态提交数（排除 verify 与 system_error） |
| accepted_count | INT | AC 提交数（同口径） |
| updated_at | TIMESTAMPTZ | |

- 写：`INSERT ... ON CONFLICT (problem_id) DO UPDATE ... + 1`（并发安全）
- 读：返回原始计数，通过率由前端现算（无提交显示 `--`）；漂移可用 `submissions` GROUP BY 重算对账

### 7.3 标签

`problem_tags`：`name` UNIQUE、`color`、`status`（`active` / `archived`）。
`problem_tag_relations`：`problem_id` / `tag_id`，UNIQUE(`problem_id`,`tag_id`)。

- 仅 admin 维护；**归档不删除**：既有关联保留并继续展示，但不再可选、不出现在激活列表
- 打标：请求体 `tags: string[]`（≤8、去重），值为激活标签名；未知 / 已归档返回 `1001`

### 7.4 `test_cases`

测试点行**不可变版本化**，集合成员资格由 `active_case_ids` / `pending_case_ids` 定义。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | UUID | PK，行身份永不变更、永不删除（历史结果外键恒有效） |
| problem_id | UUID | NOT NULL, FK |
| name | VARCHAR(64) | NULL |
| input_oss_id | VARCHAR(512) | 对象 key `problems/{pid}/cases/{cid}/input` |
| expected_output_oss_id | VARCHAR(512) | 对象 key `.../output`，NULL 表示无 .out |
| origin_id | UUID | NULL, FK → test_cases.id（改版时指向被取代原行） |
| sort_order | INT | NOT NULL DEFAULT 0 |
| created_at / updated_at | TIMESTAMPTZ | |

- 行一经被任一列表引用即**不可变**：改名 / 换内容一律新增行
- 保存 = 写 pending：未改动点沿用原 id（零拷贝），改动点为新行 id，删除点不出现
- 验题通过 + 显式 apply 才 `active := pending`；被取代旧行退役留档，不清理
- **展示样例不落本表**（存 `problems.samples`），正式判题只用 active 集

创建和编辑题目可传 allowed_languages。详情返回生效范围、has_sqlite_standard 布尔值，管理者另见 pending_languages。切换 SQLite 判定方式时已有生效点随新范围一起暂存，验题和邀请读目标范围，普通提交读生效范围。仅 SQLite 时新增点有输入且省略 expected_output 表示无输出文件，空字符串表示空文件。PATCH 旧点保留 null 或缺省不变的语义，has_output=false 移除文件，true 允许显式清空。样例 output 为 null 时省略输出区。SQLite 标准库不随 API 详情返回。

### 7.5 SPJ 特判程序

C++17 单文件 checker，存 S3，`problems` 只存 key，与测试点共用「暂存 → 验题 → 晋升」语义：

- 生效 `spj_oss_id`；暂存 `pending_spj_oss_id`（NULL / key / `''`）
- `PUT /problems/{id}/spj`（≤256KB UTF-8）、`DELETE`（写暂存移除）、`GET`（回读目标状态，暂存优先）
- **判定集**：验题用暂存 SPJ（NULL 退化生效集）；练习 / 比赛恒用生效 SPJ
- 晋升随 `POST /problems/{id}/test-cases/apply` 单事务一并完成
- `data_version` 指纹包含 SPJ 对象 key
- 判题节点按 `problem_id + data_version` 缓存编译产物 `spj.bin`，同版本只编译一次；`spj.cpp` mtime 更新则失效重编

### 7.6 `problem_verifications`

`problem_id` / `verifier_id`（通过时的实际提交人）/ `status`（`pending` / `passed` / `failed`）/ `language` / `code` / `comment` / 时间戳。索引 INDEX(`problem_id`,`status`)。

**验题邀请链接**存 Redis（`verify_invite:{token}` → `{"problem_id": "..."}`，TTL = 有效期小时数），吊销即删 key，不建表。提交验题代码须携带有效邀请链接（bearer，不绑定具体验题人，登录用户即可）；无链接时仅题目管理角色（出题人 / 组织管理员 / 系统管理员）可自行提交；链接无效 / 过期 / 与题目不匹配返回 `2003`。

### 7.7 端点

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | /problems | public / auth | 题库列表。默认仅 published+public；`scope=mine` 管理视图（admin 全量 / 其余见当前所在组织题聚合 ∪ 本人创建的全站题（组织题原作者退出后不再有可见性））；`mine=true` 仅本人已发布全站题；可叠加 `status` / `ownership`（`solo`/`org`，其它值 1001）/ 难度闭区间；`tag` 支持重复传参（如 `tag=图论&tag=入门`，至多 20 项，匹配全部所选标签，旧单标签保持兼容）；列表项带 `needs_reverification`、`difficulty`、计数；登录带 `solved`（true/false/null） |
| GET | /problems/tags | public | 激活标签列表 |
| GET | /admin/tags | admin | 全量标签（含归档） |
| POST/PUT | /admin/tags、/admin/tags/{id} | admin | 新增 / 改名改色 |
| POST | /admin/tags/{id}/archive | admin | 归档 |
| GET | /problems/{id} | public / owner | 题目详情（按可见性；**不含测试点**） |
| GET | /problems/{id}/editorial | 题目可见者 | 官方题解（community 模块注册；带 contest_id 时比赛未结束返回 3002） |
| GET | /problems/{id}/test-cases | 题目管理者 | 测试点列表（目标状态合并视图 + `updated_at`） |
| POST | /problems | admin | 创建全站题（组织题走 `/orgs/{id}/problems`；团队题只来自引用） |
| PUT | /problems/{id} | 题目管理者 | 编辑题目（`tags` 全量替换；`difficulty` 非负整数） |
| PUT | /problems/{id}/test-cases | 题目管理者 | 全量替换**暂存集**（旧对象异步清理；生效集不动） |
| PATCH | /problems/{id}/test-cases | 题目管理者 | 增量改暂存集（upserts / delete_ids；同 id 不得两处出现 1001；未知 id 3001） |
| POST | /problems/{id}/test-cases/apply | 题目管理者 | 显式生效（测试点 + SPJ 一并晋升；无暂存 3002、未验 3002） |
| PUT/DELETE/GET | /problems/{id}/spj | 题目管理者 | 设 / 移除 / 回读暂存 SPJ |
| PUT | /problems/{id}/samples | 题目管理者 | 全量替换展示样例（同时更新 `samples_updated_at`） |
| POST | /problems/{id}/verify | 题目管理者（发起）/ auth（提交） | 双模式：`code+language` 为提交，否则为发起 |
| GET | /problems/{id}/verify/invite | 题目管理者 | 查询当前有效的验题邀请链接（无 / 已失效返回 null） |
| GET | /verify-invites/{token} | public | 解析验题邀请（返回题面与样例，不含测试点与题解） |
| POST | /problems/{id}/publish | 题目管理者 | 发布（须已验 + active 非空 + 无暂存改动 + 样例未晚于 verified_at） |
| POST | /problems/{id}/archive | 题目管理者 | 归档 |
| POST | /admin/problems/import | admin | 题目包导入（FPS / Polygon / Kattis-ICPC；`format=auto` 自动识别） |
| GET | /admin/problems/{id}/export | admin | 单题导出（`format=fps` XML / `polygon` / `icpc` ZIP） |
| GET | /admin/problems/export | admin | 批量导出 ZIP（`ids` ≤20；`format=fps/polygon/icpc`） |

> 测试点 / 样例不走独立上传：`input` / `expected_output` 内容（各 ≤8MB）由后端生成 key 并上传 S3；样例直接存库（≤64KB）。不生成测试点归档 ZIP，前端 ZIP 只在浏览器内解压。

### 7.8 题目包导入 / 导出（FPS / Polygon / Kattis-ICPC）

详细目录结构、字段映射与限制见 `docs/problem-formats.md`。导入端点支持
`format=auto|fps|loj|polygon|icpc`，默认 `auto`，以及 `visibility=public|private`，默认 `public`。所选可见性用于本批所有新题（含草稿），不改变发布状态规则，也不修改被跳过的重复题。导出端点支持
`format=fps|polygon|icpc`，Kattis-ICPC 额外支持 `version=2025-09|legacy-icpc`；缺少可导出标程时导出不完整迁移包并附 `WARNING.txt`。

FPS 导入（`POST /admin/problems/import` 与 CLI `python -m scripts.import_fps_problems` 共用核心），逐题建库：

- 有测试点 → `published`（回填 verified_at / published_at；含带可重建 checker 的题）
- 无测试点 → `draft`
- `<sample_input>` / `<sample_output>` → 写 `problems.samples`
- `<spj>` 带源码 → 写生效 SPJ（`spj_oss_id`），有测试点即 published，无需重新验题
- `<spj>` 仅标记无源码 → 跳过（无法重建 checker）
- `<difficulty>` → 写 `difficulty`；同标题默认不再无条件跳过（仅标题 + 题面 sha256 都相同才 duplicate）；单题失败不阻断
- `<tag>` / `<tags><tag>` → 自动关联题目标签：已存在标签复用，未知名按名新建（启用、无颜色），同名已归档标签恢复为启用后关联；每 item ≤8 个
- 导入人即 owner；CLI 保持默认 public；不设题目数上限；导入压缩包 ≤256MB、单 XML ≤256MB、累计解压 ≤256MB

导出**只导出生效集**（active 测试点、生效 SPJ、samples）；字段反向映射（`note`→`hint`、`background`→`source`、`difficulty`→`<difficulty>`）；题目标签写回 `<tag>`（与导入往返一致）；单次 ≤20 题、总量 ≤256MB；附件下载为原始响应不经信封。

**题面图片双向转换**：FPS 支持 Markdown `![](url)` 的 base64 内嵌图；Polygon / Kattis-ICPC 包支持题面目录中的相对图片文件，导入时上传到导入人 `users/{owner}/images/` 并改写引用。单张 ≤5MB、单题 ≤20MB；导出时站内插图转回自包含/包内文件（FPS 为 base64，Polygon / ICPC 为包内图片文件）。

**题目包格式补充**：
- Polygon：`problem.xml` + `problem-properties.json` / `problem.html`；记忆限制单位为**字节**；`assets/checker` C++17 testlib checker 写生效 SPJ；`assets/interactor` / 交互题为 `unsupported`。
- Kattis-ICPC：`problem.yaml` + `data/{sample,secret}` + 题面 + `submissions/accepted`；支持 `legacy` / `legacy-icpc` / `2025-09`；`scoring` / `interactive` / `custom output validator` 为 `unsupported`；测试分组拍平。
- 状态新增 `unsupported`；单题结果可带 `warnings: string[]`；导入汇总带 `format`（`fps` / `loj` / `polygon` / `icpc`）。
- `loj` 为 LibreOJ FPS 专用解析：从 `description` 的 Semantic-UI HTML 拆出 description / input / output / note 与 `samples`；`fps` 保持本 OJ 标准 FPS 语义。
- 包内 `build` / `run` / 校验器不执行；ZIP 路径穿越、符号链接、超限解压、DTD/实体拒绝，详见 `docs/problem-formats.md`。

### 7.9 错误码

`3001` 题目不存在；`2003` 不可见 / 越权；`3002` 发布未验 / 归档后编辑；`1001` 测试点类型或大小不符；`3003` 重复发起验题。

---

### 云端代码草稿

每条记录只属于登录用户，表 `user_code_drafts` 以 (user_id, problem_id, language) 为复合主键，保存原样 UTF-8 代码与数据库更新时间；不创建提交、评测任务或历史版本。更新采用 PostgreSQL 原子 upsert，成功写入顺序决定最终内容，相同代码不重复更新时间。

- `GET /api/v1/users/me/code-drafts/{problem_id}/{language}`：不存在时 `data=null`，存在时返回 `{code,updated_at}`。
- 同地址 `PUT`，仅接受 body `{code}`，返回保存后的 `{code,updated_at}`；允许空字符串。上限 64 KiB UTF-8、每用户 200 个题目语言组合；已有记录可直接更新；新增记录达到上限时，在同一个数据库事务内按 updated_at 从旧到新淘汰该用户最久未更新的草稿（同时间按题目 ID、语言决胜），再保存新草稿。无固定过期时间，不影响提交记录、其他用户或浏览器本地缓存；读取和相同内容写入不刷新更新时间。仅旧本地草稿首次导入可传 X-Draft-If-Absent: true，若并发已有云端记录则返回该记录且不覆盖；普通 PUT 始终按最后成功写入。
- 两种请求均需 `context` 查询参数及真实上下文 ID。裸题 `problems`、个人交互 `personal`、组织 `orgs`（org_id）、团队 `teams`（team_id）、题单 `problem-sets`（set_id）、团队题单 `team-sets`（team_id/set_id）、比赛 `contests`（contest_id）、团队比赛 `team-contests`（team_id/contest_id）、作业 `homework`（team_id/homework_id）、验题 `verify`、受邀验题 `verify-invite`（凭证仅放 X-Verification-Invite 请求头）。复用各题目入口的当前授权及语言约束，历史草稿不能产生题目访问权，不接受用户 ID，管理员也只能读写本人草稿。
- 虚拟参赛仅使用本地草稿，不提供云端入口。返回私有 no-store，草稿正文和验题令牌不进入路径或审计日志。

## 8. 题单

### 8.1 `problem_sets` / `problem_set_items`

`problem_sets`：`title` / `description` / `team_id`（NULL=非团队）/ `org_id`（NULL=非组织）/ `source_org_id` / `source_set_id`（团队导入来源）/ `owner_id` / `visibility`（`public` / `private` / `team_visible` / `org_visible`）/ `status`（`active` / `archived`）。

```sql
CHECK (
  (team_id IS NULL     AND org_id IS NULL     AND visibility IN ('public','private')) OR
  (team_id IS NOT NULL AND org_id IS NULL     AND visibility = 'team_visible') OR
  (team_id IS NULL     AND org_id IS NOT NULL AND visibility = 'org_visible')
)
CHECK (source_org_id IS NULL OR team_id IS NOT NULL)
```

索引：INDEX(`owner_id`,`status`)、INDEX(`team_id`,`visibility`)、INDEX(`org_id`,`status`)、INDEX(`source_org_id`)、UNIQUE(`team_id`,`source_set_id`) WHERE `source_set_id IS NOT NULL`（同团队同来源只导入一次）。

`problem_set_items`：`problem_set_id` / `problem_id` / `sort_order` / `added_by` / `created_at`。索引 UNIQUE(`problem_set_id`,`problem_id`)、INDEX(`problem_id`)。

### 8.2 端点

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | /problem-sets | public / auth | 题单中心：仅公开且未下线的全站题单；`mine=true` 为本人题单 |
| POST | /problem-sets | admin | 创建全站题单（`team_id` 为空） |
| GET | /problem-sets/{id} | public / owner | 题单详情（条目按 sort_order **分页**：`page/page_size`；返回当前页 `items` + 全量 `item_ids` / `items_total` / `solved_count`；`can_manage` 标记；条目 `unavailable` 表示不可作答、`can_open` 表示当前入口可读，历史条目和进度保留） |
| GET | /admin/problem-sets | admin | 管理视图（全量；`ownership` 过滤 solo/team/org） |
| GET | /orgs/{id}/problem-sets | org 角色 | 预设题单列表（成员可见；已下线仅 org_admin 视图） |
| POST | /orgs/{id}/problem-sets | org_admin | 创建预设题单（恒 `org_visible`） |
| GET/PUT | /orgs/{id}/problem-sets/{sid} | org 角色 / org_admin | 详情（题目分页，字段同 §8.2）/ 编辑元信息 |
| PUT | /orgs/{id}/problem-sets/{sid}/items | org_admin | 批量编排（全量替换；候选人见 §3.3；重复 3003） |
| PUT | /orgs/{id}/problem-sets/{sid}/items/batch | org_admin | 按页批量编排（统一保存：删除 / 本页重排 / 末尾追加一次提交） |
| POST | /orgs/{id}/problem-sets/{sid}/items | org_admin | 增量编排：在末尾添加单题 |
| DELETE | /orgs/{id}/problem-sets/{sid}/items/{pid} | org_admin | 增量编排：移除单题（不在题单中 3001） |
| PUT | /orgs/{id}/problem-sets/{sid}/items/{pid}/position | org_admin | 增量编排：移动单题到从 0 开始的位置并重新排序 |
| POST | /orgs/{id}/problem-sets/{sid}/archive | org_admin | 下线（软归档） |
| POST | /teams/{tid}/problem-sets/import | 团队管理者 + 来源组织管理员 | 从预设题单一键导入（同组织；同源仅一次；整体回退） |
| GET | /problem-sets/{id}/problems/{pid} | public / owner | 题单内题目详情（**统一入口**，题单可见 + 归属校验） |
| POST | /problem-sets/{id}/problems/{pid}/submissions | auth | 题单内交题（`practice`） |
| PUT | /problem-sets/{id} | admin | 编辑元信息 |
| PUT | /problem-sets/{id}/items | admin | 批量编排（全量替换；候选见 §3.3；重复 3003） |
| PUT | /problem-sets/{id}/items/batch | admin | 按页批量编排（统一保存：删除 / 本页重排 / 末尾追加一次提交） |
| POST | /problem-sets/{id}/items | admin | 增量编排：向末尾添加单题（重复 3003） |
| DELETE | /problem-sets/{id}/items/{pid} | admin | 增量编排：移除单题（不在题单 3001） |
| PUT | /problem-sets/{id}/items/{pid}/position | admin | 增量编排：移动单题到 0-based 位置并重排 |
| POST | /problem-sets/{id}/archive | admin | 下线 |

> 团队题单的创建 / 编排 / 下线 / 列表 / 详情走 `/teams/{tid}/problem-sets*`（§6.5），不走本模块统一入口；
> 预设题单只走 `/orgs/{id}/problem-sets*`，不承接交题 / 排行榜 / 提交记录；
> 归档题单（`archived`）不进入普通列表：团队、组织普通成员即使持有原链接也不能访问归档题单详情或其题单上下文内的题目、交题、自测及榜单等入口（2003）。当前团队管理者 / 组织管理员仍可按归属查看归档题单并执行原有授权操作；站点管理员身份不代替团队成员与管理角色。归档只改变题单来源，不撤销题目其他独立合法来源，不影响已创建的作业快照、历史提交和评分。
> 全局 `GET /problem-sets/{id}` 不返回团队题单与预设题单（owner 身份也不例外），二者仅各自上下文可见。
>
> 团队题单只读扩展（§6.5）：`GET /teams/{tid}/problem-sets/{sid}/board`（团队成员；成员按总分排行分页，其后按题目顺序返回各题最高分数组，不含提交明细）、`GET /teams/{tid}/problem-sets/{sid}/submissions`（仅团队管理者；分页，支持昵称 / 语言 / 状态 / 题目筛选）、`GET /teams/{tid}/problem-sets/{sid}/submissions/{sub_id}`（仅团队管理者；代码 + 逐测试点，校验题单归属、提交来源与在册成员）。排行榜、提交记录与详情均只包含本团队来源的练习，排除其他团队、个人、组织来源及作业、比赛、验题。团队题单详情同样支持 `page/page_size` 分页与增量增删 / 移动（`POST /items`、`DELETE /items/{pid}`、`PUT /items/{pid}/position`）；编排页统一保存走按页批量接口 `PUT /items/batch`（`page/page_size` + `removed_problem_ids` / `appended_problem_ids` / `ordered_problem_ids`，单事务删除、本页重排、末尾追加，不触碰其他页）。

### 8.3 错误码

`3001` 题单不存在 / 题目不在题单中；`2003` 越权 / 不可见；`3003` 题目重复 / 预设题单重复导入；`1001` 编排含未发布或不可见题目 / 可见性非法 / 跨组织导入 / 团队未归属组织 / 导入含不可引用题目（整体回退）。

---

## 9. 比赛

### 9.1 `contests`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | UUID | PK |
| title | VARCHAR(128) | NOT NULL |
| description | TEXT | Markdown |
| announcement | TEXT | 公告（赛时可改，空 = 未发布） |
| announcement_updated_at | TIMESTAMPTZ | NULL |
| logo | VARCHAR(512) | 经 `/files/upload/image` 上传的 URL |
| contest_type | VARCHAR(16) | `public` / `team` |
| team_id | UUID | NULL, FK → teams.id |
| owner_id | UUID | NOT NULL, FK → users.id |
| rule_type | VARCHAR(8) | `ACM` / `IOI` |
| start_time / end_time | TIMESTAMPTZ | NOT NULL |
| register_start_time / register_end_time | TIMESTAMPTZ | NOT NULL |
| freeze_offset_seconds | INT | NOT NULL DEFAULT 0 | 封榜 = 结束前 N 秒 |
| board_frozen | BOOLEAN | NOT NULL DEFAULT false |
| frozen_at | TIMESTAMPTZ | NULL | 进入封榜时刻（滚榜揭晓边界） |
| status | VARCHAR(16) | NOT NULL DEFAULT 'scheduled' | `scheduled` / `running` / `finished` |
| created_at / updated_at | TIMESTAMPTZ | |

```sql
CHECK (register_end_time <= end_time)
```

索引：INDEX(`status`,`start_time`)、INDEX(`team_id`,`contest_type`)。

**参赛标识（正式比赛，公开赛与团队赛共用）**：`contests.identifier_prompt` 为 NULL 表示关闭（含历史比赛），非 NULL 表示启用；可填写 256 字的纯文本要求，空串表示无附加要求。首次有效报名后或开赛后锁定设置，不会把原有报名者事后改为实名。标识仅存在 `contest_registrations.participant_identifier`（单行、去首尾空白、1–64 字，不要求唯一），不改昵称、账号或其他比赛。

### 9.2 关联表

`contest_problems`：`contest_id` / `problem_id` / `letter` / `sort_order` / `score`（IOI 单题分值，默认 100；ACM 恒 0）。UNIQUE(`contest_id`,`problem_id`)。

`contest_registrations`：`contest_id` / `user_id` / `status`（`registered` / `cancelled`）。UNIQUE(`contest_id`,`user_id`)。

`contest_rankings`：`contest_id` / `user_id` / `problem_id` / `accepted` / `accepted_at` / `attempts` / `penalty` / `score` / `is_frozen`（历史兼容标记）。UNIQUE(`contest_id`,`user_id`,`problem_id`)。

`contest_board_snapshots`：`contest_id` / `frozen_at` / `rows`（JSONB，BoardOut.rows 的只读副本，昵称为空）/ `created_at`。每场保留最新一份；普通用户封榜期读它，管理真实榜 / 解冻后读实时榜 `contest_rankings`。

### 9.3 端点

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| GET | /contests | public | 比赛中心（公开赛） |
| GET | /admin/contests | admin | 管理视图（公开 + 团队，全部状态） |
| GET | /admin/contests/{id}/registrations | admin | 正式比赛有效报名（与 registered_count 同口径），按原始报名时间倒序；分页，keyword 可模糊匹配昵称或本场参赛标识，返回用户 ID、昵称、公开头像、本场标识和原始报名时间 |
| GET | /contests/{id} | public / owner | 比赛详情（题目带本场 `solved` 与逐题 `accepted_count` / `submission_count`） |
| GET | /contests/{id}/problems | auth（见窗口规则） | 比赛题目列表（含本场 `solved` 与逐题统计） |
| GET | /contests/{id}/problems/search | 管理角色 | 编排候选搜索（§3.3） |
| POST | /contests | admin（公开）/ 团队管理者（团队） | 创建 |
| PUT | /contests/{id} | 同上 | 编辑（`status != scheduled` 时拒绝全部字段改动，3002） |
| POST | /contests/{id}/register | auth | 关闭标识时不传正文；开启时必传 `{participant_identifier}`，依照原报名时间窗 |
| PUT | /contests/{id}/registration/identifier | auth | 仅本人有效报名，允许在开赛前修改；报名截止不影响赛前修改，开赛后不可改 |
| GET | /teams/{tid}/contests/{id}/registrations | 团队比赛管理者 | 仅本团队本场名单，字段、筛选与管理员报名名单一致 |

团队比赛报名及标识修改有相同后缀的团队上下文端点，保留成员及归属检查。本场详情只返回本人的标识；正式榜单（含封榜 / 真实榜）仅在经过原榜单可见性检查后按当前报名批量补充标识（包括置顶的本人行），不写入共享榜缓存或冻结快照。虚拟回放与其他比赛不继承。
| PUT | /contests/{id}/announcement | 管理角色 | 更新公告（赛时可改） |
| POST | /contests/{id}/extend | 管理角色 | 赛时延时：仅 running 可用（已结束 3002，结束即终态不重开），新 end_time 必须更晚 |
| POST | /contests/{id}/delay-start | 管理角色 | 赛前延迟开赛（`minutes` 分钟；开始 / 结束 / 封榜整体后移、时长不变；非 scheduled 3002） |
| POST | /teams/{team_id}/contests/{id}/delay-start | 团队管理角色 | 团队赛前延迟开赛（同上，团队上下文） |
| PUT | /contests/{id}/freeze-time | 管理角色 | 调整 / 取消封榜（已封榜或已结束 3002） |
| GET | /contests/{id}/scoreboard-show | 管理角色（**仅 ACM**，IOI 3002） | 滚榜数据包（只读不解冻）：`base_rows` = 封榜时刻前的聚合（`created_at < frozen_at`），`final_rows` = 全量聚合，`steps` = 二者之差按「最终名次从差到好」排列 |
| GET | /contests/{id}/board | auth | 榜单（封榜时普通用户读只读快照；`reveal=true` 管理角色 / 全局 admin 读实时榜，含封榜期成绩）；响应含 `me`（当前用户自己的榜单行，与所读榜同源：封榜后为封榜快照成绩，不暴露封榜期真实成绩；未参赛为 null） |
| GET | /teams/{team_id}/contests/{id}/board | team 角色 / 管理者 | 团队赛榜单（封榜时普通成员读只读快照；`reveal=true` 团队管理者读实时榜，含封榜期成绩）；全局 admin 通过全站端点只读浏览 |
| GET | /contests/{id}/board/{uid}/{pid}/accepted | auth（管理随时 / 赛后） | 单格 AC 提交 |
| POST | /contests/{id}/unfreeze | 管理角色 | **仅赛后**手动解冻（running 时 3002） |
| GET | /contests/{id}/problems/{pid} | auth（见窗口规则） | 比赛内题目详情（统一入口） |
| POST | /contests/{id}/problems/{pid}/submissions | auth | 比赛交题（赛后自动标记补题） |
| POST | /contests/{id}/problems/{pid}/run-code | auth（同比赛内看题资格） | 自测：复用比赛窗口、邀请、题目归属及可见性检查，不计分不落库 |
| POST | /teams/{tid}/contests/{id}/problems/{pid}/run-code | 团队成员（同比赛内看题资格） | 团队比赛自测，额外校验团队与比赛归属 |
| POST | /contests/{id}/virtual-sessions/{sid}/problems/{pid}/run-code | 已加入且进行中 | 虚拟比赛自测，重新验证原赛资格、题目归属与场次时间 |
| GET | /contests/{id}/submissions | 管理随时 / 赛中已报名者仅本人 / 赛后有比赛访问权的登录用户 | 提交记录列表。全站赛与团队赛的提交列表及榜单单格成功提交均返回 `letter`、`problem_title` 及提交者 `user_id` 和 `nickname` |
| GET | /contests/{id}/submissions/{sid} | 同上 | 提交详情（统一入口，含 `problem_title`）；赛中报名者访问别人的提交与不存在的提交一样返回 404（3001） |
| GET | /contests/me | auth | 我的比赛 / 报名（`status` / `keyword` 筛选；`MyContestItem` 附 `team_id` 供前端回团队上下文） |

全站赛与团队赛的提交记录共用规则：管理者随时可看，赛前对其他人关闭；从开赛到结束前，已报名选手只可看自己的比赛提交（不含赛前测试）。后端先限制提交人，再统计总数、筛选、分页。赛后向有访问权的登录用户开放（含未报名者），团队赛仍限团队成员或管理者。榜单单格成功提交的查看时机不变。正式比赛、虚拟场次和作业详情必须返回 `submissions_scope`，它是当前请求者的服务端快照（`own` 仅自己、`all` 当前场次全量、`denied` 不可看），`server_now` 为 UTC 服务端采样时间。后续查询仍独立校验权限。

**比赛阶段与时钟**：访问授权、普通比赛列表及详情统一以服务器 UTC 时间为准：赛前为 `now < start_time`，赛中为 `start_time <= now < end_time`，赛后为 `now >= end_time`。详情 `server_now` 与窗口判定同一时刻；正式提交的阶段与创建时间使用同一请求快照（虚拟赛以场次时间窗为准）。存储状态供状态机、管理列表及封榜处理，不参与普通看题窗口判断。

**比赛用题**：正式赛的列表、题面和提交统一校验比赛窗口、题目归属及发布状态。团队赛中有完整看题资格的参赛者可读写已由当前团队引用的同组织题，无须额外的组织角色。缺失引用、跨组织或归档的题目不进入比赛可做列表，详情与交题返回 3001。虚拟赛要求全部题目满足同一条件，任一不可用返回 3002。赛中隐藏标签和题解入口的规则保持不变。
**比赛可见性与邀请**（`visibility`，独立于 `contest_type`）：`listed` 为原行为（迁移默认值），`unlisted` 只允许本场管理者、当前链接已兑换者或已正式报名者进入。公开比赛中心、团队普通列表不展示隐藏场次，团队管理者可使用 `GET /teams/{team_id}/contests?manage=true`；站点后台管理列表仍可见。本人已报名或参加过的列表可见团队赛，退队后仍保留正式赛和虚拟赛的锁定历史（隐藏徽标和说明，不能从该记录进入比赛）。隐藏场次历史仅包含本人实际报名或参加过的记录，额外要求当前有效的比赛管理权、报名资格或邀请授权；团队赛还须具备当前有效的团队成员角色。不向已失去资格者返回摘要。

| 层次 | 规则 |
| --- | --- |
| 身份和团队 | 站点与团队角色沿用既有规则。团队比赛的邀请兑换、报名、虚拟参赛仍要求该团队的成员资格；入场链接不会赋予任何团队角色或比赛管理权。 |
| 场次入场 | `ContestPolicy` 统一判定。隐藏比赛无资格时按不存在处理。兑换绑定当前比赛、登录用户和链接代次，不依赖浏览器中反复附带原始令牌。 |
| 报名 | 显式 `REGISTER` 权限同时计算详情的 `can_register` 和实际报名，入场不是报名。已报名用户不因重签或撤销而失去报名及入场资格。 |
| 看题和交题 | 仍由原赛程与报名状态控制；未报名者补题只看公开题。虚拟赛先检查原赛入场和可补题资格，再检查虚拟场次参与身份；虚拟链接不代替原赛邀请。 |
| 记录和榜单 | 正式记录继续按比赛角色与赛程分为本人/全部/不可见，真实榜仍须管理权。隐藏比赛的提交从比赛页面读取，不通过题目管理视角取得其他用户记录（站点后台管理员除外）。 |

| 方法 | 路径 | 权限与语义 |
| --- | --- | --- |
| PUT | /contests/{id}/invite-link | 本场管理者；为隐藏比赛生成或重签，返回 `{token}`，仅首次响应回传明文 |
| DELETE | /contests/{id}/invite-link | 本场管理者；撤销当前链接及其未报名者资格 |
| POST | /contests/{id}/invite-link/redeem | 登录；`{token}`，成功返回 `{contest_type,team_id}`，不报名 |

详情仅本场管理者收到 `invite_link_active` 布尔值。数据库只保存链接的哈希；修改可见性、兑换、撤销与重签互斥；正式报名用共享锁与这些写操作互斥，不阻塞其他用户正常报名，已兑换但未报名者在当前版本被撤销或替换后需重新兑换。比赛从隐藏改回公开列表时原链接失效。


**窗口规则**：赛前（`now < start_time`）仅本场管理者可看题和免报名测试提交；赛中须**已报名**；赛后向所有登录用户开放（补题不计榜单）。未报名者赛后只能看公开题，私有题按 `3001` 处理（不泄漏存在性）。`contest_id` 由服务端从请求上下文推导，不信任客户端。

公开赛和团队赛的详情返回 `can_test` 与 `can_submit`。测试提交沿用比赛入口，可传查询参数 `test_only=true`，若比赛已开始则拒绝（3002），防止旧页面误交。阶段由服务端按交题时权限和时间确定，判题完成时间及后续赛程变动不影响阶段。赛前测试使用本场赛制，比赛记录列表和详情仅向比赛管理者展示测试记录，赛后仍隐藏。提交者可看自己的评测结果。测试不参与实时榜、封榜快照、滚榜、单格 AC、个人活跃、题目通过率、团队累计或做题状态。

**逐题统计口径**：`accepted_count` = 本场 AC 去重人数，`submission_count` = 本场提交条数；均只计 `submit_type=contest` 且 `contest_phase=official`。封榜期对非管理角色的统计按封榜边界（`frozen_at`）截断，与榜单同口径；管理角色与解冻后为全量实时值。详情与列表端点共用该口径。

**详情页 tab**：赛前对非管理角色隐藏，赛中仅已报名可见，管理角色随时可见，赛后全员恢复。

### 9.4 计分

- **ACM**：全测试点通过才有分（AC = 单题满分，否则 0）；罚时 = 首次通过时间 + 首次通过前可计罚的错误提交数 × 罚时系数（默认 20 分钟）；编译失败（CE）与系统错误（SE）均不计尝试数、罚时或滚榜步骤；原始提交记录保留。派题携带 `stop_on_failure` 短路
- **IOI**：每题取历史最高分，总分 = 各题最高分之和；单点分值 = 单题满分 ÷ 测试点数
- 每次正式提交进入可计分终态，在同一数据库事务内锁住该选手该题的榜单格，仅按该格正式提交重新聚合。ACM 以实际提交时刻而非回包先后来判定首过与罚时；IOI 取历史最高分并记录是否通过。实时榜、封榜快照与解冻重算使用同一套规则。

### 9.5 封榜与解冻

- 封榜由 `contest_transition` 周期任务按配置的绝对 `freeze_time` 自动触发：置 `board_frozen=true`，`frozen_at` 记为 `freeze_time`，并按 `created_at < frozen_at` 从 submissions 生成**只读快照**（`contest_board_snapshots`）；调度延迟不改变 cutoff——封榜是「普通用户不看到封榜期结果」，不是停止统计
- **实时榜 `contest_rankings` 始终随判题更新**（含封榜期提交）；封榜期新提交不改变普通用户快照，但管理真实榜（`reveal=true`）可见
- 封榜前提交、封榜后才出终态的：到达时按 `frozen_at` cutoff 重建快照（提交时间在封榜前即计入）；重建在结果 commit 后异步执行（30s 去抖），不阻塞判题结果上行与节点容量释放，普通用户最多延迟一个去抖窗口看到快照更新
- **解冻只能由管理角色手动触发且仅赛后可用**；解冻直接切回实时榜（实时榜已包含封榜期提交，无需回填），比赛结束**不自动解冻**

**滚榜（赛后颁奖大屏）**：`GET /contests/{id}/scoreboard-show`，**仅 ACM**——IOI 是部分分制，没有「过 / 没过」的翻盘叙事，端点返回 `3002`。数据包两端都由 submissions 现算且同一聚合口径：`base_rows` 只取 `created_at < frozen_at`（`frozen_at` 缺失时回退 `freeze_time`，均缺则回退开赛时刻），`final_rows` 取全部，`steps` 即二者之差，按「最终名次从差到好」排列，使每支队伍结算后名次单调不变差（domjudge 式滚榜不变式）。`final_rows` 的每格带 `accepted_at`，供大屏算一血。

### 9.6 错误码

`3001` 比赛不存在；`2003` 未报名 / 非团队成员 / 赛前题目不可见；`3003` 重复报名；`3002` 报名截止 / 已开始或已结束 / 解冻时机错误；`1001` 编排含未发布或不可见题目；`4002` 全局并发上限。

---

### 9.7 虚拟参赛

公开赛和团队赛结束且未封榜或已解冻时，登录用户可以创建虚拟比赛。无需报名原赛，但须具有全部比赛题目的赛后访问和交题权限，所有题目均须已发布。团队赛按原比赛 team_id 校验团队状态、当前在册身份和团队角色。每次查看场次、参加、读题、交题和查看结果均重新校验。链接仅用于定位场次。使用当前生效的题面与测试数据，历史排名仅供参考。

- `contest_virtual_sessions` 保存 id（UUID 主键）、contest_id、user_id（创建者，均为外键）、start_time、end_time、created_at、finished_at（均为 TIMESTAMPTZ，finished_at 仅兼容旧版提前结束记录）及 penalty_factor（INT，创建时罚时分钟数）。保留索引 (user_id, start_time)。
- `contest_virtual_participants` 保存 session_id、user_id（外键，联合主键）和 joined_at（TIMESTAMPTZ）。索引 (user_id, session_id)。创建者自动加入，无额外管理权限。其他人通过链接主动加入，可在开赛前或赛中加入，截止前重复加入幂等。未加入者只看到比赛概况和人数，赛前对所有人隐藏题目、榜单及提交。
- 创建和加入时按用户锁定并校验时间冲突。同一原赛已有本人加入的未结束场次（待开始或进行中）时，重复创建直接返回原场次，不重新排期；结束后可再次创建。加入已有场次和预约不同原赛的规则不变，实际参加的区间不能重叠，首尾相接允许。统一按 UTC 服务端时钟划分 scheduled / running / finished。服务端按原赛时长计算 [start_time, end_time)，不可暂停或提前结束，中途加入者与其他选手同时结束。无需创建定时任务。截止前受理的提交即使迟到判完也有效。过期提交拒绝，赛后补题走原赛入口。

以下接口均需登录，前缀为 `/contests/{cid}/virtual-sessions`。时间格式错误、需要创建新场次时开始时间已过等参数错误返回 1001，团队权限不足 2003，场次归属不符、未加入、跨场次或超出提交可见范围等返回 3001，场次时间重叠、原赛不可用或不在操作时间窗返回 3002。

| 方法 | 相对路径 | 用途 |
| --- | --- | --- |
| GET | 根路径 | active（本人已加入的该原赛未结束虚拟场次 ID；多场时优先返回开始最早者）、solved（已通过题数） |
| POST | 根路径 | 可选 `start_time` 为带时区的未来时间，缺省或 null 即时开赛。已有未结束场次时忽略新的开始时间并返回原场次摘要 |
| POST | /{sid}/join | 加入同一场次，返回场次摘要 |
| GET | /{sid} | 可选 board=auto / room / history；include_records 和 include_board 默认 true，置 false 则分别不读取 records 或 rows/me（空数组/null）。题目统计与本人 pending（待判或评测中）不受投影控制。返回 session、detail（本场比赛详情）、joined、now、frozen、board_mode、me、rows 和 records（赛中本人、赛后本场全员的提交摘要；pending 仍仅指本人）。赛前及未加入时 me 为 null，榜单、题目和提交为空 |
| GET | /{sid}/problems/{pid} | 比赛期间读取题面，隐藏题解、标签和难度 |
| POST | /{sid}/problems/{pid}/submissions | 比赛期间交题，入参 language、code，返回 submission_id 和 status |
| GET | /{sid}/submissions/{record_id} | 赛中仅本人、赛后本场参赛者可查阅本场全部提交详情；赛前、非参赛者和跨场次返回 3001 |

个人中心使用 `GET /contests/me/virtual-sessions?page=1&size=20&keyword=...` 按开始时间倒序查询本人加入的虚拟比赛。摘要包含 id、contest_id、team_id、title、logo（原比赛头像，未配置为 null）、start_time、end_time、finished_at、status、running。本接口另返回 registered_count（本虚拟场次实际参加人数，含创建者；locked=true 时为 null），不读取原比赛报名人数。虚拟参与记录不写入正式报名表。

站点管理员通过 §12.3 的独立接口查看全站场次。管理员访问前台场次链接时仍受上述参赛规则限制。

**榜单及计分**

- 本场榜单包含全部虚拟参赛者，按统一开始时间计算 ACM 罚时，IOI 取本场各题最高分。历史回放榜单将本场参赛者与原比赛 official 成绩合并，排除所有已加入者的原成绩，一血按开赛后的相对用时比较。默认单人显示历史回放，多人显示本场榜单。均沿用正式排序。
- 历史榜按已用时向下取整至 30 秒，聚合严格早于回放边界的正式提交。到达原赛相对封榜点时冻结其他人的成绩和题目统计，自己的成绩继续更新。结束后自动揭榜，历史榜使用正式终榜。提交详情和列表只取当前虚拟场次，赛前/未加入为 denied、赛中 own、赛后 all；原赛回放人员的代码不随回放公开。
- 虚拟提交不进入原赛提交列表、详情、作答状态、逐题统计、封榜、滚榜或排名。按补题口径计入个人与题库统计。

---

## 10. 判题与沙箱

### 10.1 `submissions`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | UUID | PK |
| user_id | UUID | NOT NULL, FK |
| problem_id | UUID | NOT NULL, FK |
| problem_title_snapshot | VARCHAR(255) | 创建提交时服务端快照；0083 一次性补当时合法可读的旧记录，无法恢复为 NULL；仅供授权详情和本人历史，不参与权限判断 |
| contest_id | UUID | NULL, FK（`submit_type='contest'`） |
| sqlite_revision | INT | SQLite 验题记录派发前的测试集版本，其余为 NULL |
| verification_id | UUID | NULL, FK（`submit_type='verify'`） |
| submit_type | VARCHAR(16) | `practice` / `contest` / `verify` / `homework`（提交业务类型） |
| context_type | VARCHAR(16) | 提交来源为 `personal` / `global` / `org` / `team` |
| context_org_id | UUID | NULL, FK → organizations.id（组织来源 / 团队所属组织） |
| context_team_id | UUID | NULL, FK → teams.id（团队来源） |
| rule_type | VARCHAR(8) | `ACM` / `IOI` 赛制快照（练习 / 验题为 NULL） |
| language | VARCHAR(32) | `python3.12` / `cpp17` / `java21` / `sqlite` / `php8.3` |
| code | TEXT | 应用层按 UTF-8 字节校验 ≤64KB |
| status | VARCHAR(24) | `pending` / `judging` / `accepted` / `wrong_answer` / `time_limit_exceeded` / `memory_limit_exceeded` / `output_limit_exceeded` / `runtime_error` / `compile_error` / `system_error` |
| dispatch_token | VARCHAR(64) | 当前派发令牌（uuid4 hex）；重新派发覆盖，结果落库按 `judging + 令牌` 原子消费，旧执行者迟到结果被拒 |
| score | INT | 服务端按赛制派生 |
| time_used_ms / memory_used_kb | INT | 峰值 |
| error_message | TEXT | 编译错误 / 运行错误 |
| contest_phase | VARCHAR(8) | 比赛提交必填 pre / official / post / virtual（赛前测试、正式、补题、虚拟），其他类型 NULL |
| virtual_session_id | UUID | 仅 virtual 必填，FK → contest_virtual_sessions.id，独立索引 |
| homework_id | UUID | 仅作业必填，FK → homeworks.id，context_type=team |
| is_late | BOOLEAN | 仅作业补交为 true |
| created_at / updated_at | TIMESTAMPTZ | |

团队题单提交写入 `context_type=team`、实际 `context_team_id` 及团队所属 `context_org_id`。历史记录缺少可靠团队来源时不推断、不回填，仍可在本人历史中查看。团队题单内个人做题标识沿用个人全局状态，与本团队排行榜成绩分开。

索引：INDEX(`user_id`,`problem_id`,`created_at DESC`)、INDEX(`contest_id`,`created_at`)、INDEX(`verification_id`)、INDEX(`status`)、INDEX(`context_type`,`context_org_id`)、INDEX(`context_type`,`context_team_id`)。

性能索引（0059）：`submissions(status, updated_at)`（维护巡检）、`submissions(user_id, created_at)`（个人提交分页）、`user_sessions(last_active_at) WHERE revoked_at IS NULL`（在线用户）、`problems.title gin_trgm_ops`（题库标题模糊搜索）。

性能索引（0064）：`submissions(context_type, created_at)`（管理端按来源过滤 + 时间分页）、`submissions(submit_type, created_at)`（按提交类型过滤 + 分页）。同迁移把仍为旧默认值的 `sandbox.judge_concurrency` 从 8 提升到 32。

```sql
CHECK (
  (submit_type='practice' AND contest_id IS NULL     AND verification_id IS NULL) OR
  (submit_type='contest'  AND contest_id IS NOT NULL AND verification_id IS NULL) OR
  (submit_type='verify'   AND verification_id IS NOT NULL AND contest_id IS NULL) OR
  (submit_type='homework' AND contest_id IS NULL AND verification_id IS NULL AND homework_id IS NOT NULL)
)
CHECK (
  (context_type='personal' AND submit_type='practice' AND context_org_id IS NULL
    AND context_team_id IS NULL AND contest_id IS NULL AND homework_id IS NULL AND verification_id IS NULL) OR
  (context_type='global' AND context_org_id IS NULL AND context_team_id IS NULL) OR
  (context_type='org'    AND context_org_id IS NOT NULL AND context_team_id IS NULL) OR
  (context_type='team'   AND context_team_id IS NOT NULL)
)
```

### 10.2 `submission_test_case_results`

`submission_id` / `test_case_id`（ON DELETE SET NULL，历史结果保留）/ `status` / `time_used_ms` / `memory_used_kb` / `score` / `output`（兼容列，新结果写空串；历史数据为 S3 key，不再读取）/ `message`（SPJ stdout ≤2KB 或 SQLite 固定类别，其他为 NULL）/ `created_at`。

UNIQUE(`submission_id`,`test_case_id`) WHERE `test_case_id IS NOT NULL`、INDEX(`test_case_id`)。

> **运行输出不保存、不在提交详情回传**（生产单点上限 5MB×20 点会形成 100MB 级 JSON，详见 §10.10）；**期望输出不记录 / 不返回**（防反推答案）。用户自测 stdout 仍按 §10.8 即时回传，不落库。

### 10.3 语言执行配置 `sandbox.languages`

自 0086 起，完整语言设置保存在 `system_configs` 的 `sandbox` 域，唯一键为 `sandbox.languages`。JSONB 对象以语言标识为键；每个值存储下列字段及原有 `id`、`created_at`、`updated_at`。节点本机执行器、可用语言和 gRPC 能力协议不变；存储字段不代表可以通过管理 API 更改沙箱能力。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| language（对象键） | 字符串（1–32 字符） | 唯一且区分大小写 |
| cpu_limit | INT | CPU 时间上限（ms） |
| time_ratio / memory_ratio | REAL | 有效限制 = 题目限制 × 比例（系统基准固定为 1.0，各语言可配置） |
| memory_min_mb | INT | 有效内存下限 |
| process_limit | INT | 进程数 |
| filesystem_readonly | BOOLEAN | 默认 true |
| output_limit_kb | INT | 输出上限（默认 5120） |
| disk_quota_mb | INT | 沙箱可写区配额 |
| cpu_cores | INT | 核数上限 |
| network_enabled | BOOLEAN | 默认 false |
| is_enabled | BOOLEAN | 默认 true |

> 节点运行时状态（在线 / 负载 / CPU / 内存）为热数据存 Redis `sandbox:node:<id>`，不落库。

### 10.4 语言限制换算

- 有效时间 = `problems.time_limit_ms × time_ratio`（向下取整）
- 有效内存 = `max(memory_limit_mb × memory_ratio, memory_min_mb)`
- 固定系统基准使用题目原始时间和内存，倍率为 1。C++17、SQLite 初始 1/1，Python 3.12 初始 3/2，Java 21、PHP 8.3 初始 2/2。管理员通过 GET /admin/configs/language-ratios 获取配置，PUT 同一路径以 {items: [{language, time_ratio, memory_ratio}]} 只调整该对象中的时间、内存倍率；其他字段保持原样，通用配置 PUT 禁止替换整个对象。倍率为 (0, 100] 内的有限数，拒绝未知和重复语言。自测和正式派发共用换算。
- 全局语言级配置，**不做 per-problem 覆盖**

### 10.5 赛制计分

提交行原生携带 `rule_type`，派题与计分按快照执行，不依赖比赛上下文：

- **ACM**：全通过 = 单题满分（`contest_problems.score`，未配置 100）否则 0；派题带 `stop_on_failure=true`——节点在首个非 accepted 点后停止，仅回传已执行点
- **IOI / 练习 / 验题**：单点分值 = 满分 ÷ 点数，仅通过计分；练习 / 验题满分 100

### 10.6 SPJ 判定协议

```
<workdir>/spj <input> <user_out> <answer>
```

- 三参数协议不变（兼容 Testlib 的可选报告文件参数）。SPJ 执行时环境变量 `PIGEONOJ_SOURCE` 指向 `/box/submission/source`，内容为当前提交的原始源码字节（UTF-8 保持原样），按二进制读取即可。
- 源码每提交准备一次，由各测试点复用；独立临时目录仅在 SPJ 运行时只读挂载（普通用户运行、SPJ 编译均不可见），不进入题目数据或 SPJ 编译缓存，提交结束清理。
- 无需题目配置或 API/数据库改动。依赖该能力的特判须在全部判题节点升级完成后启用，避免旧节点缺少环境变量导致判定不一致。

- 退出码：`0` = accepted；`3` / `4`（testlib `_died` / `_fail`）= 整个提交 `system_error`；其余 = wrong_answer（含 `_wa`=1、`_pe`=2；`16+分值` 部分分不支持）
- stdout（UTF-8 ≤2KB）作为该测试点 `message` 落库
- 限制：编译预算与提交代码一致、每作业编译一次（不跨作业缓存）；运行时间 `max(2×单点时限, 5000ms)`、输出上限 16KB
- 特判程序自身 TLE / MLE / RE / 超限 → 整个提交 `system_error`，`error_message` 固定 `special judge program failed`，**不回传编译器输出或 stderr**（防泄露源码）

### 10.7 端点

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| POST | /submissions | auth | 提交判题 |
| GET | /submissions/{id}/status | owner | 轻量轮询，成功数据仅含 `{ status }`，枚举与详情一致。不存在或非本人均返回 404 / 3001 |
| GET | /submissions/{id} | owner | 提交详情（含 `problem_title`、逐测试点状态 / 用量 / SPJ 信息；不含运行输出与期望输出）。验题可附 `X-Verification-Invite` 请求头重新校验当前邀请资格 |
| GET | /submissions | auth | 本人学习提交，与最近提交同样排除验题与赛前测试 |
| GET | /problems/{id}/submissions | 题目管理者 | 授权范围内的摘要和 can_view_code，非站点管理员不列个人练习 |
| GET | /problems/{id}/submissions/{sid} | 题目管理者 | 题目管理者仅本人或站点管理员可看源码，其他人 3001 |
| POST | /problems/{id}/run-code | auth | 用户自测（不落库不计分）；受邀验题可在请求中附当前题目的有效 `invite_token`，仍须登录并受同样的运行限制 |
| GET | /sandbox/health | admin | 沙箱节点健康 |
| GET | /admin/submissions | admin | 全站提交面板（提交类型 / 用户 / 题目 / 状态 / 语言 / `problem_scope` 来源筛选） |

**提交校验**：语言须在 `sandbox.languages` 白名单且启用；代码 ≤64KB；user+problem 冷却（4001）+ 全局并发上限（4002）。练习 / 比赛 / 题单 / 团队提交统一在 `SubmissionService` 前置校验。
**提交详情响应**：上述提交详情端点（`/submissions/{id}`、`/problems/{id}/submissions/{sid}`、比赛 / 团队 / 团队题单提交详情）统一返回提交人 `user_id` 与 `nickname`（用户记录缺失时 `nickname` 为 `null`），前端评测结果页据此展示提交人主页链接。

本人提交详情先确认提交归属，再按当前个人练习资格判断实时题名访问权与锁定状态；本人验题记录在当前题目管理或有效验题邀请权限下也可显示题名，本人比赛记录复用该提交所属比赛的当前题面与提交记录权限。所有已授权的评测详情统一读取 `problem_title_snapshot`；新记录由服务端在创建时保存，旧记录由 0083 迁移一次性按迁移时可证明的题名读取资格补全（迁移时题名并非原始题名）。无法安全确定的旧记录保持 NULL，所有评测详情均不回源实时题名。失去资格时详情返回 `locked=true`，旧记录无快照则题名返回 `null`。代码与评测结果仍归本人可读。快照不刷新、不授权；仅本人通用详情可在当前题名失权后读取自身快照，其他详情仍须通过原有归属及上下文门控。邀请凭证只由验题结果入口当次提供，不保存至提交记录；这些读取资格不赋予个人练习、收藏或其他用户提交的访问权。
**越权**：`submit_type=contest` 的 `contest_id` 由服务端推导；`submit_type=verify` 校验 `verification.verifier_id` 与当前用户一致。

### 10.8 用户自测

- 输入：代码 + 语言 + 可选 stdin（各 ≤64KB）；输出：仅 stdout 与运行元信息（状态 / 耗时 / 内存 / 错误摘要）
- 每次独立，无比对、无期望输出；不落库、不写对象存储
- 限制以该题限制为基准按语言比例换算；语言范围与 `sandbox.languages` 启用语言取交集
- 频控：`judge:selftest:` 冷却 + 全局并发上限；作业仅存在于网关内存，节点断线即置错，整链路 120s 兜底

### 10.9 判题流程（gRPC 网关）

```
提交 → 建 submissions(pending)（语言白名单 / 冷却 4001 / 并发 4002）
     → commit 后发布 judge:notify（开发 all 直接派发），通知失败仍返回提交成功
     → 网关复核全局上限，dispatch：只选 task_count < capacity 的活节点，任务数最少优先
       build_job_bundle 原子认领（UPDATE ... WHERE status='pending'）后沿双向流推 SubmitJob
       投递前复核节点容量；认领后投递失败立即回滚 pending（不占 5min 判死窗口）
     → 满载 / 无在线节点：保持 pending；节点腾容量或注册 / 重连即踢醒巡检
节点 → FetchProblemData 按 1MB 分块拉测试点到 /cache（未命中时，同题并发合并，网关全局 ≤4 路）；按比例换算有效限制
     → isolate 编译一次 + 逐点运行（ACM 串行短路；IOI/练习/验题默认 4 点并发）
     → 回传 JudgeResult（不含逐点 stdout，仅状态 / 用量 / SPJ message）；网关校验令牌后即释放节点容量，
       落库转后台受控并发（4）：写 submission_test_case_results + submissions
       + problem_counters（练习/比赛终态）或 verification 回写（验题）；落库异常重置 pending
```

**分进程网关契约**：API 和调度器通过内部 gRPC `pigeonoj.internal.v1.Gateway` 的 `ListNodes` 读取未过期连接与任务数；`RunCode` 接受已校验语言、代码、输入、换算后的资源限制和并发上限，返回自测结果。两者采用 unary 调用，空查询请求或 Pydantic JSON，字节字段用 URL-safe Base64，元数据 `x-judge-token` 必填。仅网关持有节点流与自测 Future。网关不可达时正式提交可先排队，在线节点视图返回空列表，监控标记 judge 降级；自测沿用 5001，满载沿用 4002。原节点协议和 HTTP 信封不变。

**维护循环**（进程内 asyncio，与网关同生命周期，无 Celery）：

- 30s 周期兜底；pending 不设滞留门槛（有空位即派），巡检只取提交 id 并按在线节点空闲容量限制单轮派发，无容量时空转不抢 Redis 锁
- `judging > 5min` 复位重派（先下发 CancelJob）
- Redis SETNX 防重复投递：失败 5s 冷却、成功 300s 在途保护
- 断线 / 超时回收计入 `judge:attempts:<sid>`，满 3 次转 `system_error`

### 10.10 节点网关协议

`.proto` 见 `protos/pigeonoj/judge/v1/judge.proto`（stub 生成于 `app/rpc/gen` 与 `src/judge/node/gen`，勿手改）。

- `Connect(stream NodeMessage) returns (stream ServerMessage)`：首条 Register 带令牌（`JUDGE_GATEWAY_TOKENS` 其一），不符 UNAUTHENTICATED。上行 Heartbeat / JudgeResult / RunCodeResult；下行 SubmitJob / RunCodeJob / CancelJob
- Heartbeat 带 `running_tasks` 与宿主 `cpu_usage` / `memory_usage`（0-100）；`load` 由服务端按 capacity 计算
- Register 带能力位 `supports_spj`：网关派发 SPJ 题只选支持节点（无支持节点 → `system_error`），旧节点默认 false（防止退化为默认比对静默误判）
- `FetchProblemData(ProblemDataRequest) returns (stream FileChunk)`：按 `data_version` 流式传 manifest / cases / spj.cpp，单文件按 1MB 拆片（同 path 连续追加），令牌经 metadata `x-node-token`；服务端逐文件有界预取、同时最多 4 路，峰值内存约 16MB，不整包加载
- **数据指纹** = `sha256(测试点数量 | 最大 updated_at | 特判程序对象 key)`，**按判定集统计**（练习 / 比赛用生效集，验题用暂存集）；节点按 `<problem_id>-<data_version>` 缓存，跨提交复用；同题同版本并发拉取合并为一次，缓存目录写入在线程中按序完成
- **断线语义**：连接断开即离线，其名下 in-flight 重置 pending 重派；在途自测即时置错；判题写入幂等
- **同 ID 重连竞态**：重连时 in-flight 移交新连接并清空旧副本；旧（僵尸）连接的迟到清理视为空回收
- **僵尸连接防护**：单条消息处理失败只记日志不终止流；派发与并发统计跳过超过 `max(2×心跳间隔, 心跳 TTL)` 无上行消息的节点

### 10.11 执行规范

| 项 | 规范 |
| --- | --- |
| 时间测量 | wall-clock 与 CPU 双限：`--cg --time=<秒.毫秒>` + `--wall-time=<有效时间+500ms>`；执行器另设 `有效时间+15s` 强杀。`status=TO` / CPU 超限 / wall 超 `有效时间+500ms` → TLE。展示取 meta `time`（CPU），wall 超限时取 `time-wall`（避免 sleep 类显示 0ms） |
| 内存测量 | 峰值 RSS（含子进程）为口径。`--cg-mem=<有效内存 KB>` 限制整组 RSS；`cg-oom-killed` 或峰值超限 → MLE；C++ / Python 另以 `--mem` 封顶地址空间（Java 不加，JVM 虚拟预留大）。展示取 `max-rss`（缺失取 `cg-mem`） |
| 入口约定 | C++ `Main.cpp`、Java 主类固定 `Main`、Python `Main.py`、PHP `Main.php`（以 `<?php` 开始） |
| 编译命令 | cpp17 `g++ -std=c++17 -O2 -o /box/out/Main`；java21 `javac -d /box/out`；python 免编译；PHP CLI 8.3 使用 -n -l 对整份提交做一次语法检查。编译内存取 `max(题目内存, 512MB)`；编译非 `system_error` 失败统一报 `compile_error`；提交编译失败立即返回编译结果，不准备 SPJ 或执行测试点（真实编译器/沙箱故障仍报 `system_error`） |
| 运行命令 | cpp17 `/box/prog/Main`；java21 `java -Xmx<堆上限> -cp /box/prog Main`（堆上限 = 有效内存 − 48MB 非堆预留，下限 16MB）；python `python3.12 /box/prog/Main.py`；PHP CLI `php8.3 -n` 执行 Main.php，独立 stdin/stdout，PHP 诊断写 stderr，内存由沙箱限制 |
| 标准流 | 逐点独立运行；**当前测试点 stdin 单文件**硬链接/复制到独立暂存目录后只读挂载（不挂 cases 整个目录，用户程序读不到其他 `.out`）；期望输出有文件时按 1MB 分块与 stdout 字节比较（不整份读入内存），仅长度 / 末尾空白不一致时逐行兜底；内联数据按行归一化。节点从启动前保留的文件描述符限量读取标准流；SPJ 复用同一份输出字节 |
| 默认比对 | 忽略行尾空白、末尾换行与末尾空行，行内严格 |
| 输出上限 | `--fsize=(上限+1)KB` 内核封顶（超限收 SIGXFSZ）；执行器最多读 `limit+1` 字节 → OLE |
| 沙箱隔离 | 每次运行前清空可写区；作业目录只读挂 `/box/prog`、当前 stdin 单文件只读挂 `/box/data`；SPJ 源码/二进制在独立 spj 目录编译运行，不进入用户 `/box/prog`；namespace 隔离 mount / PID / IPC / UTS / net（无网络）；`--processes` 恒下发（编译 64、运行取 `process_limit`——不给时任何 fork 报 EAGAIN）；`cpu_cores` 写 box cgroup `cpu.max`；`disk_quota_mb` 运行后可写区超限判 OLE；执行环境注入 `TMPDIR=/tmp`、`HOME=/box`、`PYTHONDONTWRITEBYTECODE=1`、`LANG=C.UTF-8` |
| box 池 | 启动时 `isolate --init --cg` 预建池（最多 8 路并行 `--init`），热路径只跑 `--run`；归还前清空可写区；超时 / meta 缺失 / **OOM 后**均标记不健康、入队由专用线程异步清理重建（不占 case worker）；等不到 box 超 60s 报 `system_error`；启动校验池容量 ≥ `capacity×(case_parallel+1)` 且并发 ≤ CPU 核数（不满足只告警） |
| 结果回传 | 每次派发生成 `dispatch_token` 并随 `SubmitJob` 下发，节点须在 `JudgeResult` 原样回传；落库按 `judging + dispatch_token` 原子消费，重派后旧执行者的迟到结果被拒；节点回传 `status` 必须命中 `SubmissionStatus` 枚举；`time_used_ms` / `memory_used_kb` 非负且封顶（24h / 16GB）；`test_case_id` 必须属于本次下发 `job.cases`；越界或非法输入整体判 `system_error`，不写入污染行 |
| 挂载点 | `--dir` 不替调用方建目录，执行器每次预建 `/box/prog`、`/box/data`；编译产物从预打开的目录逐级回收，只复制常规文件和目录（跳过链接与特殊文件），总计最多 128 MiB、4096 项、32 层，并保留可执行位（否则只读挂载后 execve 报 Permission denied） |
| 状态映射 | `status=XX` → system_error；TO / 超限 → TLE；`cg-oom-killed` 或 RSS 超限或 stderr 含 MemoryError/bad_alloc/OutOfMemoryError → MLE；SIGXFSZ 或输出超限 → OLE；RE/SG 或退出码非 0 → runtime_error；否则 ok |

> isolate 失败（box 未初始化 / meta 缺失）时回收重建 box，节点按 `system_error` 回传通用信息，不回传宿主细节。执行器只接绝对路径 argv 数组（直接 execve，不经 `/bin/sh`）。

### 10.11.1 SQLite

- 每个测试点 .in 为独立 UTF-8 初始化 SQL，可为空。外键开启，每个脚本须结束事务。自测省略 input 使用第一份公开样例，显式空串从空库开始。自测和正式判题执行同一入口。语言范围与系统白名单共同约束提交、自测和验题。范围含 SQLite 时用 SQLite 验题，禁用 SPJ。自选混合范围要求所有点有 .out，普通语言按原规则判输出，只有 SQLite 提交检查最终库。要强制检查所有提交的数据库，选择 SQL。
- Register.supports_sqlite 选择节点。SubmitJob.sqlite_reference 标记验题。TestCaseFile.has_output 区分缺省和空文件。验题逐点执行参考 SQL，仅当全部通过时由 CaseResult.sqlite_standard 回传私有逻辑快照，绑定初始化与预期输出摘要。暂存写入使旧验题失效，显式 apply 原子晋升测试点及标准库。正式任务按独立版本缓存 .dbref，校验 sqlite_standard_sha256，不重跑参考 SQL。
- 先检查执行状态，再核对结构、全表数据，最后按需比输出。主库按表名比对，列按顺序比名称、声明类型、主键位置、非空和默认值，同时核对 STRICT、WITHOUT ROWID、唯一约束的列序和方向、外键列和动作。默认值仅归一化部分 SQL 常量，不判断任意表达式等价。首版拒绝显式索引、CHECK、视图、触发器、虚拟表、生成列、自定义排序规则、AUTOINCREMENT、显式冲突策略、MATCH 和延迟约束。逐表按列顺序对 NULL、64 位整数、双精度浮点、文本、BLOB 加类型及长度编码并按出现次数比较，忽略物理顺序和隐式 rowid。
- 有 .out 时要求最后一条有效语句产生结果集，忽略末尾空语句和注释。自测与判题采用 Linux sqlite3 3.45 非交互 `-header -list` 模式的原始纯文本：有结果行时首行是 SQLite 返回的列名（含 AS 别名），列间为竖线，行末为 LF，NULL 留空，保留字段原有空格、反斜线、制表符和换行，不加转义。SQLite 按原生方式把数值转为文本，字段在首个 NUL 处结束。零行不输出列名，结果是零字节；单列的空值行占一个 LF。与 .out 逐字节比较，不补末尾换行、不转换 CRLF、不排序。出题人负责约定列名，并保证顺序稳定，包括并列行。无 .out 仍只检查最终库。自测和 ZIP 导入要求输出为有效 UTF-8 文本，不替换非法字节。
- 单库 16 MiB，快照 8 MiB，每次验题累计产物 64 MiB，快照和查询各至多 20 万行，输出另受语言配置限制。初始化或标准产物无效归系统错误。验题报告不支持的结构。隐藏点仅反馈失败类别，详情页面沿用原判题状态。

### 10.12 错误码

`1001` 语言不在白名单 / 代码或输入超 64KB；`3001` 提交或题目不存在；`3002` 状态冲突；`4001` 提交冷却中；`4002` 全局并发上限；`5001` 上游沙箱失败。

### 10.13 通过率口径

练习、作业、正式比赛、虚拟参赛与补题提交到达终态且 `status <> 'system_error'` 时对 `problem_counters` 累加：`submission_count+1`，AC 再 `accepted_count+1`；**验题与 system_error 不计入**；计数与判题落库同事务。

---

## 11. 社区

### 11.1 表

**`plaza_posts`**：`user_id` / `title`（必填）/ `description`（必填，Markdown ≤64KB）/ `status`（`published` / `removed`，无草稿态）。索引 INDEX(`status`,`created_at`)、INDEX(`user_id`,`status`)。

**`solutions`**：`problem_id` / `user_id` / `title` / `content`（Markdown ≤64KB）/ `status`（`published` / `removed`）。索引 INDEX(`problem_id`,`status`)、INDEX(`user_id`,`status`)。

**`comments`**：`user_id` / `target_type`（`solution` / `plaza_post`；CHECK 预留 `problem` / `post` / `submission`）/ `target_id` / `parent_id`（**仅允许挂一级评论**，两级存储，不提供三级楼中楼）/ `reply_to_id`（可空，指向同一 `parent_id` 下的一条回复，用于点名回复）/ `content`（≤2000 字符）/ `is_deleted`。索引 INDEX(`target_type`,`target_id`,`created_at`)、INDEX(`parent_id`)。

**`reports`**：`reporter_id` / `target_type`（新举报仅 `solution` / `plaza_post` / `comment`）/ `target_id` / `reason` / `status`（`pending` / `handled` / `ignored`）/ `handled_by` / `handled_at`。索引 INDEX(`status`,`created_at`)。

信箱表见 §11.8。`posts` 属于规划中的讨论区。

### 11.2 官方题解

官方题解即 `problems.solution`，编辑入口沿用写题向导；本模块只负责**展示**：`GET /problems/{pid}/editorial` 面向可通过题目可见性检查的任何人返回（`can_manage` 与 `can_create_solution` 随响应返回；创建能力仅来自已登录用户的当前裸题权限及题解功能开关）。题目详情不再内联渲染官方题解，前端收口到题解页「官方题解」tab。

### 11.3 比赛期题解与评论

平台**不做**「题目被进行中比赛引用即全局隐藏」的门禁：题解与评论接口只校验题目可见性，`GET /problems/{pid}/editorial`、`/solutions`、`/comments` 在题库 / 题单 / 错题本 / 团队等非比赛入口满足裸题权限时正常返回。比赛上下文的题解请求必须携带 `contest_id`（`GET /problems/{pid}/editorial?contest_id=...`、`/solutions?contest_id=...`、`/solutions/{id}?contest_id=...`），后端复用比赛题面的当前看题资格及题目归属、发布状态与组织引用检查，未结束时拒绝（已获看题资格者返回 3002）并提示赛后开放；赛后合法的私有赛题可以从该比赛入口查看题解，但不授予裸题路径、个人练习入口或题解/评论写入额外权限。`ProblemDetail.can_view_editorial` 在比赛未结束时为 false。前端 `contestGate` 继续保留作为入口守卫。是否复用已公开题目由办赛方自行保证。 用户题解详情随当前读取者返回 `can_view_comments`、`can_comment`、`can_report`、`can_edit`、`can_remove`：借比赛授权可读题解不等于裸路径可读评论、可发布题解；无裸题读取权限时也不展示题解举报入口；题解编辑与下架按原作者及站点治理权限，写入仍由各端点独立校验。团队上下文保持只读。作业题解入口除作业时间/配置开关外，仍须有独立的裸题题解读取权限。

**个人历史与当前权限**

- `GET /submissions` 是个人学习历史，排除验题与赛前测试。`GET /problems/{problem_id}/verify/submissions` 是本题本人全部验题记录，校验管理权限或有效 `invite_token`；`GET /contests/{contest_id}/problems/{problem_id}/my-submissions` 是本场该题本人正式赛提交记录，复用比赛题面及比赛记录门控，仅当前有管理权时含本人赛前测试，不含虚拟赛。两个入口沿用 `page`、`page_size` 与提交摘要响应。
- 收藏、个人题面、自测和重新提交统一检查当前练习资格。仅已发布题可练习，允许全站公开题、独立管理权、有效团队引用或当前有权补题的已结束比赛。私有全站赛题须有有效报名或比赛管理权，团队赛仍校验当前有效团队角色；仅邀请链接不授予私有题个人练习权。团队须启用，用户须同时在册且有团队角色，组织题还须同组织。已引用的全站公开题改为私有后保留团队引用授权，可继续编入本团队比赛、题单和作业，不开放其他团队新增引用。收藏幂等，添加失权返回 3001，删除仅校验本人收藏。
- 个人题面、自测与提交还须有本人收藏或有效学习提交。仅凭引用练习时不开放源题题解。每次请求独立检查，个人提交固定为 practice + personal，仅计入个人和题目统计。团队、作业、比赛统计和提交记录不接收个人练习。旧提交保留原来源。
- `GET /problems/bookmarks` 和 `GET /users/me/submissions` 返回 locked，最近提交附 context_type、submit_type、contest_phase。锁定记录保留在无关键词列表和总数中，title 或 problem_title 只返回收藏或提交创建时由服务端保存的 `problem_title_snapshot`；迁移时无法安全补全的旧记录快照为 NULL，运行时不回填；不允许按当前题名搜索锁定项。重复收藏不刷新快照。本人仍可查看自己的代码和评测结果，失权时详情同样锁定并仅使用快照。恢复授权后解锁：收藏读取当前题名，提交继续只显示快照，缺失快照统一显示占位。快照不变。
- 标签统计只聚合当前可练习题目。收藏数和可见标签每次读取重新计算，其他统计沿用 30 秒缓存。
- `GET /contests/me` 与 `GET /contests/me/virtual-sessions` 保留本人报名或参加过的记录。原团队成员资格失效时返回 `locked=true`，正式赛不返回介绍和徽标内容。其他团队对同一题的授权不会解锁原比赛。详情与比赛操作仍须独立通过原比赛权限检查。

**错题本收藏**：`user_problem_bookmarks.problem_title_snapshot` 是可空 VARCHAR(255)，新收藏由服务端写入；0083 一次性补全迁移时可证明合法可读的记录，其余保持 NULL。收藏接口本身不设比赛期门禁；比赛页面的收藏入口在比赛未结束时隐藏（纯前端）。

**题目标签**：比赛未结束时，比赛内题目详情不返回标签（`tags=[]`），避免标签泄漏解法方向；其他入口不受影响。

### 11.4 功能开关

`community.feature_switches`（JSONB，缺省键视为开启）：`solutions=false` 拒绝题解写操作；`comments=false` 拒绝评论创建；`plaza=false` 拒绝广场内容写操作——**均只影响写，浏览不受影响**，拒绝返回 `3002`。
迁移 `0085_community_switch_keys` 一次性将旧键 `solution/comment/post` 规范为上述键；广场的历史 `codes` 优先于初始种子 `post`，已有规范键（包括 false）优先于所有旧键。缺项补 true，保留其他字段与修改人、修改时间；非对象旧配置按原服务默认行为初始化为三个 true。管理 PUT 同样规范化输入，已知开关必须为布尔值，否则返回 `1001`；业务读取仍只使用规范键，不保留旧键读兼容。

### 11.5 端点

**题解**：`GET/POST /problems/{pid}/solutions`、`GET/PUT/DELETE /solutions/{id}`。创建直接 `published`，60s 频控 4002；`removed` 态作者不可编辑（恢复走 admin）。

**广场（广场内容）**：`GET/POST /plaza`、`GET/PUT/DELETE /plaza/{id}`。发布无草稿态，60s 冷却。前端广场路由为 `/plaza`，旧 `/codes` 前台链接重定向到 `/plaza`；后端 API 前缀为 `/api/v1/plaza`。

**评论**：`GET/POST /comments`、`DELETE /comments/{id}`。一级评论分页（升序，每条附前 2 条回复 + `reply_count`）；`parent_id=` 取回复分页。信箱链接在取一级评论时可传 `focus_comment_id`，按 ID 直接查本目标内的未删评论，相关一级评论提到第 1 页首条（若目标为回复，同时置于该楼的预览首条），后续页不重复，`total` 不变；无效或不可见的定位按普通排序。POST 可选 `reply_to_id` 点名同 `parent_id` 下的一条回复（不能指向已删除回复；仍保持两级存储，`parent_id` 指向回复仍返回 3002）；评论输出含 `reply_to`（被回复回复的 `id`、`author`、`is_deleted`，目标软删后 `author=null`、`is_deleted=true`）；3s 频控（按目标 / 父评论隔离）。

**举报**：`POST /reports` 仅接受 `solution`、`plaza_post`、`comment`（同用户同目标 pending 中重复 3003，60s 频控）。私信目标 `message` 返回 HTTP 400 / 1001，不创建记录。
`POST /admin/reports/{report_id}/handle`：`handled` = 通过举报并**实际处置被举报内容**（题解 / 广场内容置 `removed`，评论 `is_deleted=true`）；`ignored` = 仅驳回举报、不动内容。

**管理**：`GET /admin/reports`、`GET /admin/reports/{report_id}`、`POST /admin/reports/{report_id}/handle`、`GET /admin/solutions*` + `PUT /admin/solutions/{id}/status`、`GET /admin/comments/{id}` + `PUT /admin/comments/{id}/status`（无独立评论列表页）、`GET /admin/plaza*` + `PUT /admin/plaza/{id}/status`（见 §12.3）。

### 11.6 数据所有权

- 题目可见性继承：题解 / 评论的一切读写先过题目访问检查，无权用户一律 `2003`（不泄漏存在性）
- 团队上下文引用或直接编排的题目即真实题（全站 / 组织），题解 / 评论按题目自身权限提供（无独立题目实体，无"只读回源"特殊处理）；仅因团队引用或容器取得题面权限的成员，不显示无权访问的裸题题解入口
- 软删评论若有未删回复，列表返回占位行（`content=null`、作者置空）；无未删回复则整行隐藏
- 对回复的点名回复仍挂在同一一级评论下，通过 `reply_to` 展示被回复者；被回复回复软删后 `reply_to.author=null`、`reply_to.is_deleted=true`
- 举报人身份不向被举报方暴露；`removed` 内容仅作者与 admin 可读

### 11.7 错误码

`3001` 不存在；`2003` 越权 / 题目不可见；`3002` 比赛门禁 / 开关关闭 / 目标不可评 / removed 态编辑；`3003` 重复举报；`4001`/`4002` 频控。

---

### 11.8 信箱

所有接口使用 `/api/v1/inbox` 前缀，要求已登录。分页列表默认 20 条，上限 50。

| 方法与路径 | 语义 |
| --- | --- |
| GET /unread-count | 未读互动条数 interaction、未读私信条数 private_message、未读系统通知条数 system 和三者之和 total |
| GET /system | page、page_size、unread（默认 false），按时间倒序返回本人收到的系统通知 |
| POST /system/read | 可选查询参数 nid，缺省仅标记本人全部系统通知已读 |
| POST /system | 仅站点 admin 可发平台公告，其他用户 2003。title 1–120 字符、content 1–4000 字符，均为去首尾空白后的纯文本 |
| GET /notifications | page、page_size、unread（默认 false）。时间倒序，返回事件、触发人、评论摘要（最多 160 字）、原文标题和定位 ID |
| POST /notifications/read | 可选查询参数 nid，缺省标记自己的全部互动通知已读 |
| GET /comments/{cid} | 按公开评论列表的时间和 ID 顺序返回 page、parent_id、reply_page，一级每页 10 条，回复每页 100 条 |
| GET /conversations | page、page_size，按最新消息倒序，含 peer、latest、unread |
| GET /conversations/{pid} | pid 是对方用户 UUID。返回 peer、blocked（本人是否拉黑对方）、waiting_reply（是否已达到陌生人上限）、is_following（本人是否关注对方）、is_followed_by（对方是否关注本人）、items。默认最近 50 条，after 或 before 传同一会话的消息 UUID，结果按发送顺序排列 |
| POST /conversations/{pid} | 表单字段 content 为统一的 Markdown（1–2000 字符，去首尾空白），可重复的 images 为附件；可选 UUID client_message_id 是本次发送的幂等标识，reply_to_id 是同一会话被引用消息 UUID。使用 multipart/form-data。返回新消息或同一发送的原记录，image_count 为附件数 |
| GET /messages/{mid}/images/{index} | 会话双方读取未移除消息的第 index 张图片，索引从 0 起，无权或越界返回 404 |
| POST /messages/{mid}/read | 仅推进本人在该会话的已读位置，重复和过期请求安全 |
| GET / PUT /settings | 三个事件同名布尔开关默认开启，receive 为 all（默认）/ following（收件人关注的用户）/ none，整份保存 |
| GET /blocks，PUT / DELETE /blocks/{pid} | 本人的私信黑名单、添加、移除 |

- `system_events` 保存 kind、created_at、可空的来源 source_id（申请或举报 ID）、公告发布者 publisher_id 和展示字段。一次加入申请与一次审批分别生成一个事件，共用申请 ID 但独立唯一约束；其他处理只生成一个事件。收件表 `system_receipts` 主键为 (user_id, event_id)，read_at 为空表示未读。系统通知不受互动偏好、拉黑或私信设置影响。
- 团队加入申请（公开申请与邀请链接申请）成功写入时，同事务投递 team_join_requested 给当前在册的团队创建者和管理员，共享事件、独立收件记录。只有当前仍拥有团队管理权限的收件人获得审批入口 team_id；团队摘要/详情的 pending_application_count 仅向该团队创建者和管理员返回真实待审核数量，其他用户恒为 0。通知已读不影响申请状态。历史待审申请纳入计数，不补发通知。
- 团队审批仅投递给申请人，team_join_approved / team_join_rejected 带审批时团队名称 title，仅通过时返回 team_id。团队详情继续校验当前成员权限。举报处理仅投递给举报人，report_handled / report_ignored 带 report_type，不回显被举报正文、身份或处理人。上述通知仅针对上线后的处理操作。
- system_notice 平台公告在发布时向所有 active、frozen 账号写入独立收件记录，含发布者，不补发给后注册账号。公告正文只保存一次，不支持撤回。响应不含 source_id、publisher_id 或其他收件人信息。
- `notifications` 按 (user_id, comment_id) 唯一，保存 kind、created_at、read_at。创建题解或广场评论时分别通知原作者（solution_comment、plaza_comment），回复通知被回复评论的作者（comment_reply；回复一级评论时即一级评论作者，点名回复某条回复时通知该回复作者）。跳过自己，同一人优先使用启用的回复提醒。开关只影响后续事件。删除评论仅返回删除标志和通知元数据，原文下架或失权不返回原文、评论、作者及关联 ID。
- `conversations` 按排序后的用户 UUID 对 (a,b) 唯一，首次发送建会话，行锁串行化发送。`messages` 保存 UUID、递增 seq、会话、发送者、正文、时间、移除标记。last_seq 和 `conversation_members` 的 last_read 使用内部序号，未读排除本人和已移除消息。
- `inbox_settings` 每用户一行，`user_blocks` 按用户和对方组成联合主键。禁止自发和自拉黑（3001）。对方非 active、双方任一拉黑、收信偏好拒绝时禁止发送（3002），历史仍可读。收件人未关注发件人且从未回复时最多发三条。文字、图片、图文每次发送均计一条，包含已被移除的消息，超限 3002。每人每秒一次，频控 4002。
- 私信使用 Tiptap 编辑并保存 Markdown，0069 将旧正文转义一次，保留消息和已读位置。`messages.image_keys` 为非空 JSONB 数组，按附件顺序保存服务端生成的私有对象键，不对外返回。每条最多 4 张 JPG、PNG、WebP 或 GIF，每张 ≤5 MiB，标记为 `![image](attachment:0)` 等，上传图片和评论共享配额。读取返回图片字节，禁止共享缓存。历史已移除消息仍不在会话中提供正文与图片。
- 新客户端每次逻辑发送生成新的 `client_message_id`，弱网重试复用原 UUID 及相同接收方、正文、附件（顺序、原始字节和 MIME）和引用。数据库按 (sender_id, client_message_id) 唯一，事务级锁串行化同标识请求；完全相同的已完成发送直接返回原记录，不再计频控、附件上传或未读，也不受之后的发送门禁变化影响。标识被不同负载或接收方重复使用时返回 409 / 3002。旧客户端可省略标识，仍按原发送规则处理。
- 引用必须是同一会话中现存、未移除的消息，否则返回 404 / 3001。发送、历史及会话 latest 统一返回 `client_message_id` 和 `reply_to`（可空），后者仅含 id、sender_id、content、image_count，不递归、不返回对象键。引用源被移除或消息本身被移除时不返回引用内容；旧消息的新增字段为 null。数据库外键同时约束引用目标会话相同。
- 私信不提供举报入口；管理员不通过举报访问私信正文或图片。迁移 0072 删除旧私信举报及其处理结果通知和收件记录，不修改私信、附件、会话及其他举报。

## 12. 管理 / 运维

**授权变更审计**。数据库表 `access_changes` 记录角色授权、组织与团队成员关系、团队题目引用以及题目的组织归属、状态和可见性变化。由 PostgreSQL 行触发器与业务写入同事务生成，回滚不留记录。仅保存字段白名单，不存题面、代码或请求正文。没有新增对外接口。

| 字段 | 语义 |
| --- | --- |
| id、created_at | 自增主键和事务时间 |
| actor_id、request_id | 已认证写请求的用户与请求标识，无请求上下文时可为空 |
| resource、resource_id、operation | 来源表、行 ID 和 INSERT / UPDATE / DELETE |
| before_state、after_state | 变化前后的 JSONB，包含相关用户、角色、作用域、资源 ID 或状态；新增前、删除后为空。相同状态不重复记录 |


> 本节端点权限全部为 `admin`。

### 12.1 `system_configs`

KV + 分域（`category`：`site` / `auth_email` / `team` / `contest` / `sandbox` / `log` / `community`）。UNIQUE(`category`,`config_key`)；`updated_by` / `updated_at`。

| 域 | 关键配置 |
| --- | --- |
| site | `site.name` / `logo` / `icp` / `default_theme` / `register_enabled` / `banners`（首页轮播）/ `announcement`（系统公告） |
| auth_email | `email.code.expire_seconds` / `resend_seconds` / `max_attempts`；`email.verify_enabled`；`email.smtp.host/port/username/password/sender/smtp_mode`；`email.template.code_html`（占位符 `{code}` / `{purpose}`） |
| team | `invite.expire_hours`、`team.apply.review_rule` |
| contest | `contest.freeze_default_seconds`、`contest.penalty_factor_minutes` |
| sandbox | `sandbox.judge_concurrency`、`sandbox.cooldown_seconds`、`sandbox.languages`（结构与编辑范围见 §10.3–10.4） |
| log | `log.retention_days`、`log.record_get_logs` |
| community | `community.feature_switches` |

- SMTP `smtp_mode`：`ssl`（465）/ `starttls`（587）/ `plain`（25）；端口 0 时按模式推导。host 为空时开发 / 测试环境打印验证码到日志，**生产返回 `5001`**（不静默失败）
- `*.password` 类配置管理接口一律掩码返回 `******`，提交掩码值视为未修改
- PostgreSQL 是唯一配置源；普通业务读取经共享 Redis 按域缓存（硬 TTL 30 秒）。管理写入先提交 PostgreSQL，再同步将涉及域的最新已提交快照写入 Redis；同步完成才返回成功。在途旧读取和延迟写入不能把新值覆盖为旧值。Redis 不可达时回源数据库；若提交已成功但 Redis 同步失败，接口明确告知已保存但未同步，可重试相同设置。Redis 恢复时尚未过期的旧快照最多存活至原 30 秒 TTL。配置读取降级不替代其他依赖 Redis 的判题排队、频控等功能。
- 自测和正式派发（含验题）均优先从 Redis 取一次完整的沙箱域配置，按强类型校验；冷缓存、失败或损坏时回源 PostgreSQL。一次派发的所有测试点共用同一份限制，禁用或缺失的语言不允许运行，损坏的权威配置不能退化为默认限制。管理列表仍从 PostgreSQL 读取真实修改人、时间；包含密码的 SMTP 配置直接从数据库读取，不复制密码到 Redis。

### 12.2 日志表

- **`request_logs`**：`request_id` / `user_id` / `method` / `path` / `status_code` / `ip_address`（解析后真实客户端 IP）/ `user_agent` / `duration_ms` / `extra`（JSONB，沙箱执行子记录按 request_id 归入）。索引 INDEX(`user_id`,`created_at`)、INDEX(`path`,`created_at`)、INDEX(`created_at`,`id`)；进程内有界队列 + 单写协程批量落库（100 条或 200ms，关闭时 drain），队列满时 GET 日志可丢弃、写操作 / 异常日志兜底直写
- **`login_logs`**：`user_id` / `email` / `action`（`login`/`logout`/`register`/`reset_password`/`change_email`）/ IP / UA / `success` / `reason`
- **`exception_logs`**：`level`（`error`/`warning`/`fatal`）/ `message` / `traceback` / `request_id` / `user_id`

> 沙箱执行日志归入 `request_logs.extra`，**不单独建表**；请求体不明文回传（脱敏摘要）。

### 12.3 端点

**后台永久删除**（仅全站 admin）。`kind` 取 `problems`、`problem-sets` 或 `contests`。

- `POST /admin/deletion/{kind}/eligible` 接收最多 200 个 UUID 组成的数组，返回其中当前可删除的 ID。列表仅对这些行启用删除，确认框显示对象标题。
- `DELETE /admin/deletion/{kind}/{id}` 锁定父行后重新检查，成功返回 null。无权限 2003，不存在 3001，状态或引用冲突 3002。删除及资源引用索引变更在同一事务内完成，文件留给资源管理回收。
- 题目仅限从未发布、未验题、无测试点及版本记录的空测试集草稿。有提交、非零统计、收藏、云端代码、团队引用、编排、作业、题解、评论或举报等记录时禁止删除，保留归档入口。仅清除标签关联和空计数。
- 题单只移除自身与编排，保留全部题目。被作业或导入副本引用时只能归档。
- 比赛须为 scheduled 且数据库当前时间早于开赛时间。存在报名、邀请授权、提交、榜单、封榜或虚拟参赛记录时禁止删除。仅移除比赛及其编排。迁移 0090 为 submissions.contest_id 补充外键（NOT VALID 保留既有行），对评论和举报的题目目标加键共享锁，避免并发新增悬空引用。


| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | /admin/users | 用户列表 |
| GET | /admin/virtual-sessions | 按开始时间倒序查询全站场次。keyword 匹配原比赛名、团队名、参赛人昵称或场次 UUID 前缀，支持 status（scheduled / running / finished）和 contest_type（public / team）。返回 §9.7 摘要及 creator_id、creator_nickname、team_name、rule_type、participant_count、submission_count。场次和提交列表均按 page、page_size 分页（默认 1、20，上限 100） |
| GET | /admin/virtual-sessions/{sid} | 场次摘要、participants（user_id、nickname、joined_at）、problems 和真实 board（仅本场，含封榜期成绩，无历史回放，me 为 null） |
| GET | /admin/virtual-sessions/{sid}/submissions | 本场提交摘要，按提交时间倒序，支持 keyword（提交人昵称）、problem_id、language、status，列表不含代码。场次不存在返回 3001 |
| GET | /admin/homeworks | 全站作业，按创建时间倒序。keyword 匹配作业、团队、组织名或布置人昵称，status 为 scheduled / running / closed（未开始 / 进行中 / 已截止），allow_late 为布尔筛选。返回 id、title、team_id、team_name、team_status、org_name、creator_nickname、problem_count、member_count 及四项可调设置。与下方成员接口均按 page、page_size 分页（默认 1、20，上限 100） |
| GET | /admin/homeworks/{hid} | 上述字段及 instructions、按作业顺序排列的 problems（id、title、org_id） |
| GET | /admin/homeworks/{hid}/members | 成员成绩，keyword 按昵称搜索，范围、排名与 §6.7 一致 |
| PATCH | /admin/homeworks/{hid} | 只接受 starts_at、due_at、allow_late、show_editorial 的非空子集，成功返回 null。作业开始后锁定开始时间，修改的时间必须在未来，截止时间须晚于开始时间。允许延期重开，不重算历史补交标记和成绩。时间冲突或团队已解散返回 3002 |
| GET | /admin/users/lookup | 按邮箱**精确**查找（仅 active，返回最小公开字段） |
| GET | /admin/users/online | 在线面板（5 分钟窗口；排除仍冻结、封禁、注销账号及无效会话；同 `user_id + device_info` 去重，每行 = 一台设备；`keyword` 模糊匹配昵称 / 邮箱） |
| GET | /admin/submissions | 全站提交面板。历史字段 `problem_scope` 按提交入口（personal / global / team / org）展示和筛选，附 `team_name`、`org_name`、`contest_title`、`rule_type`、`contest_phase`、`homework_title`、`is_late`。支持 `submission_id`、`problem_id` 精确查询，`submission_prefix`、`problem_prefix` 按 UUID 前 8 位十六进制跨页匹配，`contest_title` 和 `source_name` 分别按比赛名称、来源团队或组织名称模糊匹配。各条件取交集 |
| PUT | /admin/users/{id}/roles | 全局角色授权（**整体替换**唯一角色，仅 admin / user，其他角色返回 1001） |
| POST | /admin/users/{id}/ban、/unban | 封禁 / 解封 |
| POST | /admin/users/{id}/freeze、/unfreeze | 冻结（`duration_minutes` 1–10080，缺省 15）/ 解冻 |
| GET/PUT | /admin/configs | 系统配置（分域） |
| GET | /site-config | 公开站点配置（白名单：name/logo/icp/default_theme/register_enabled/email_verify_enabled/banners/announcement） |
| POST | /files/upload/avatar | 头像（≤2MB，≤10 次/小时） |
| POST | /files/upload/image | 公共图片（≤5MB，≤30 次/小时） |
| POST | /files/upload/site-logo | 站点 Logo（≤5MB，≤10 次/小时） |
| GET | /files/{object_key} | 公开文件读取（仅 `blobs/public/`、`users/`、`site/logo/` 前缀；`immutable` 长缓存 + ETag；可选 `?w=96/192/384/640/960/1280` 返回 WebP 缩略图） |
| GET/DELETE | /admin/logs/{type} | 日志查询 / 导出、一键清空（type ∈ request/login/exception） |
| GET | /admin/resources | 管理员资源目录：从 PostgreSQL 查询和分页，不遍历对象存储、不扫描业务表。支持 keyword（对象键字面子串）、kind、status，默认 page=1、page_size=20，上限 100；按 last_modified 倒序、object_key 倒序决胜，未知时间排最后。返回全局 summary、过滤后 total、items；旧 refresh 参数不触发扫描。 |
| GET | /admin/resources/preview | 仅预览管理员仍有管理权限的生效/暂存测试点及 SPJ；合法 UTF-8 最多前 64KiB，二进制内容不返回，历史孤儿及私信资源不可预览。 |
| POST | /admin/resources/reconcile | 管理员主动推进一页对象元数据对账（最多 200 条），返回 processed、complete；只读取对象元数据，不下载或删除资源。 |
| POST | /admin/resources/cleanup | 管理员必须显式提交 object_key 与 confirm=true；retry 默认为 false，仅已登记且待恢复的 deleting 行可显式提交 retry=true 按同键条件重试；仅对符合条件的 private/inbox 结构化原件执行单个永久删除，返回 removed=true。后端重新验证完整性、引用、最新元数据和并发写入条件；不满足条件返回 409，存储结果不确定返回 503。不提供自动批量删除。 |
| GET | /admin/sandbox/status | 沙箱状态（读 Redis `sandbox:node:<id>`） |
| GET | /admin/system/status | 服务器状态采样快照。`services.storage` 表示 S3 端点 TCP 状态，`services.minio` 为旧前端保留相同值。新快照的 `meta.degraded_sources` 使用 `storage` 标识对象存储异常。（宿主机资源 / 后端容器 / 依赖健康 / 判题节点与提交队列 / 5 分钟请求窗口。`requests` 新增 `avg_ms/p95_ms/p99_ms`（窗口内最近 10000 次，空样本为 null），`process` 新增 `db_checked_out/db_capacity`（签出连接数 / 配置上限，未采样或无上限时对应值为 null）；15s 采样。分进程时 requests 汇总所有 API Worker，process 为调度器及其容器和连接池，端点只读 Redis 快照，过期或不可读时 sampler_ok=false。本地 all 只读内存快照） |
| GET | /admin/reports、/admin/reports/{id}，POST /admin/reports/{id}/handle | 举报列表 / 单条详情（含 `reporter_id` 和 `reporter_nickname`，仅管理员可见） / 处理（`handled` / `ignored`） |
| GET / PUT | /admin/solutions*、/admin/plaza*；GET /admin/comments/{id} + PUT /admin/comments/{id}/status | 社区内容治理（下架 / 恢复、软删 / 恢复；评论无独立列表页） |
| 见 §7.7 | /admin/problems/import、/export | 题目包导入 / 导出（FPS / Polygon / Kattis-ICPC） |
| 见 §7.7 | /admin/tags* | 标签管理 |
| 见 §5.5、§6.5、§9.3、§8.2 | /admin/orgs*、/admin/teams*、/admin/contests、/admin/problem-sets | 各模块管理视图 |

**图片链路**：非 GIF 上传即转 WebP（质量 82，超宽先缩）；解码前按头部尺寸校验 ≤40MP（上传与按需缩略图共用 2 路信号量）；前端按展示尺寸请求 `?w=` 缩略图；`/api/v1/files/` 带长缓存 + ETag，前端 nginx 对 `/api/v1/files/` 做 30 天边缘缓存。

**资源目录契约**：`scanned_at` 为已完成的元数据对账时间（未完成过则 null）；`references_complete` / `metadata_complete` 分别表示已知引用索引和对象元数据是否完成，`scan_complete` 为两者的交集。`summary.count` 与 `summary.bytes` 是当前目录条目及已知大小之和（索引未完成时不是实际桶的完整计数/容量）；`referenced_count` / `unreferenced_count` 按当前目录状态统计。条目 `size` / `last_modified` 在尚未确认对象元数据时为 null。已知引用状态为 referenced；缺失完整性、未知对象、未配置受信任来源域名的公共资源或非标准对象在没有已知引用时保持 unknown，不误报为 unreferenced。缩略图继承原图引用。每个业务表行对同一内容只计一条引用；`reference_count` 是当前已知引用条数，`reference_sources` 按 `source_type` 分组，仅返回类型和 count，不披露引用行 ID 或私有内容。索引未完成时数量仅代表已知值。`can_cleanup` 由服务器按完整索引、无任何已知引用、资源族及 30 天保留期等清理约束计算；public、thumbnail、other 一律不是物理清理候选。cleanup_pending 标识未完成的清理意图；can_retry_cleanup 标识当前具备恢复候选条件。两类操作都必须明确确认、同键执行且重新校验，不替代删除时的实时校验。不能将「未发现引用」等同于「可安全删除」，也不得自动执行永久删除。资源列表及预览均采用 `Cache-Control: private, no-store`。

### 12.4 深分页查询

三张日志表统一「延迟关联 + id 决胜列」：

```sql
SELECT r.* FROM <log_table> r
JOIN (SELECT id FROM <log_table> [WHERE ...]
      ORDER BY created_at DESC, id DESC LIMIT :n OFFSET :m) p ON p.id = r.id
ORDER BY r.created_at DESC, r.id DESC
```

子查询走覆盖索引只取主键（Index Only Scan），深页代价只随索引深度增长；`id` 决胜列保证翻页不重不漏；API 契约不变（page / page_size + 精确 total）。

### 12.5 错误码

`2003` 非 admin；`3001` 用户 / 配置 / 日志不存在；`1001` 配置值格式错误。

---

## 13. 附录：实现状态与明确不做

### 13.1 实现状态

| 模块 | 状态 |
| --- | --- |
| users / files / orgs / teams / problems / problem-sets / contests / judge / community / admin | 已实现（端点与数据模型如上） |
| 组织化改造（组织实体 / 组织题库 / 团队引用来源切换 / tutor 下线） | 已实现 |
| 判题链路（gRPC 网关 + isolate 节点 + 维护循环 + SPJ + 用户自测） | 已实现 |
| 信箱 | 已实现互动通知、一对一私信及系统通知，讨论区暂未开放 |
| 团队加入申请与审批通知 | 已实现申请提醒、待审数量以及通过和拒绝通知 |

### 13.2 明确不做

**全局**

- 不引入 WebSocket / SSE 实时推送（榜单前端轮询）
- 不引入 Celery / 外部消息队列（判题用进程内 asyncio gRPC 网关）
- 不引入子任务 / 分组加权计分（总分 = 通过测试点分值之和）
- 不建权限表（`permissions` / `role_permissions`）——功能权限应用层按角色 code 分支
- 题目可限定语言范围，时间与内存统一按系统基准及全局语言比例换算
- 不建独立沙箱日志表 / 独立验题判题表（归 `request_logs.extra` / 复用 `submissions`）
- 不用 Kubernetes / Docker Swarm；业务实体统一 PostgreSQL，Redis 只放短生命周期数据

**用户**：不做第三方 OAuth；不做邮箱解绑；注销后数据不物理删除

**组织**：不做邀请链接 / 加入申请审批；不建组织角色表；组织题不进题库中心；跨组织不互通；不设组织级比赛

**团队**：邀请链接不设撤销 / 人数 / 一次性限制；不建团队角色表；解散后资源归档不物理删除

**题库**：仅管理员可永久删除符合 §12.3 的未使用草稿；团队题不设「升级公开」通道；SPJ 仅 C++17 单文件（不支持部分分 / 多文件 / 数据生成器）；测试点不向前端暴露下载 / 预签名 URL；难度分不自动校准；通过率不落库为比率字段

**题单**：下线走 archived，管理员永久删除限制见 §12.3；团队题单与预设题单不进题单中心

**比赛**：运行中题目不锁定；不做实时榜单推送；不允许迟交 / 补交（但允许赛后补题）；不引入 OI / 子任务赛制

**判题**：沙箱默认禁网且不提供例外开关；不提供用户可控 URL 执行接口；**后端进程不执行任何用户代码**；特判程序不跨作业缓存二进制、不回传编译错误 / stderr

**社区**：评论不物理删除；不做三级楼中楼（点名回复仍归属同一一级评论并通过 `reply_to` 标记）；不做点赞与排序；不做独立管理后台评论列表页
