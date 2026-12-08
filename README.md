<p align="center">
  <img alt="Docs First" src="https://img.shields.io/badge/Docs--First-blue?style=flat-square" />
  <img alt="OJ + AI" src="https://img.shields.io/badge/OJ%20%2B%20AI-teal?style=flat-square" />
  <img alt="Platform" src="https://img.shields.io/badge/Type-Platform-purple?style=flat-square" />
</p>

<h1 align="center">PigeonOJ</h1>

<p align="center">
  <b>融合传统 Online Judge 能力与 AI 辅助能力的编程学习、训练与竞赛平台。</b><br/>
  <em>题库 · 题单 · 比赛 · 团队空间 · 沙箱判题 · AI 改码 / 编译纠错 / 出题（AI 能力规划中）。</em>
</p>

<p align="center">
  <a href="#这是什么">这是什么</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#技术栈">技术栈</a> ·
  <a href="#文档索引">文档索引</a> ·
  <a href="#仓库结构">仓库结构</a>
</p>

---

## 这是什么

PigeonOJ 是一个面向编程学习、训练和竞赛的平台：

- **传统 OJ 能力**：用户管理、题库、题单、公开/团队比赛、团队空间、代码编辑与沙箱判题。
- **AI 能力（规划中，暂缓实现）**：AI 聊天辅助、AI 修改代码（用户确认后应用）、编译错误纠错、AI 生成题目。

本项目以**文档驱动**方式开发：`docs/` 下的架构、契约、运维与工作流文档是产品契约，代码、测试与文档保持同步。

## 快速开始

- **Windows 一键启动（推荐）**：双击根目录 `run-local.bat` —— 自动拉起 PostgreSQL / MinIO / Redis，检测并安装缺失的前后端依赖，判题节点镜像缺失时才构建，并在独立窗口启动 1 个本地判题节点，执行数据库迁移与演示账号引导，随后弹出后端（默认 8000，可经 `.env` 的 `SERVER_PORT` 覆盖）与前端（5173）窗口。启动前自动清理端口上的残留进程（重复运行脚本即等价于重启）；**停止服务用 `stop-local.bat`**（直接关窗口可能留下孤儿 reload worker 占用端口）。
- **生产环境**（后端 + 前端 + 基础设施）：

  ```bash
  docker compose --env-file .env -f docker/docker-compose.yml up -d --build
  ```

- **判题节点**（默认本机 1 个；配置模板 `.env.node.example` → 复制为 `.env.node`）：

  ```bash
  docker compose --env-file .env.node --project-directory . -f docker/docker-compose-node.yml up -d --build
  ```

详细命令见 [docs/operations.md](docs/operations.md)。后端配置主文件为 [src/backend/backend.toml](src/backend/backend.toml)（`.env` / 环境变量可覆盖，模板见 [.env.example](.env.example)，本地使用 `cp .env.example .env`）。

## 技术栈

| 类别 | 选型 |
| --- | --- |
| 后端 | FastAPI · SQLAlchemy · Alembic · gRPC（判题节点网关） |
| 存储 | PostgreSQL · Redis · MinIO |
| 沙箱 | isolate（IOI 官方沙箱，cgroup v2 记账 + namespace 隔离） |
| 前端 | Vue 3 · Pinia · shadcn-vue · Tailwind CSS v4 · vue-i18n · CodeMirror 6（highlight.js 展示侧高亮） |
| 部署 | Docker Compose |

完整选型与「明确不使用的技术」见 [docs/architecture.md](docs/architecture.md)。

## 文档索引

> 按任务范围读相关文档；AI 协作工作流见 [docs/architecture.md](docs/architecture.md) §6。

| 文档 | 内容 | 何时读 |
| --- | --- | --- |
| [docs/architecture.md](docs/architecture.md) | 技术栈、分层架构、编码规范、安全与权限、AI 工作流 | 写代码前必读 |
| [docs/contracts.md](docs/contracts.md) | 数据模型、API 契约、错误码、所有权 / 可见性规则 | 改表结构 / API / 错误码时 |
| [docs/operations.md](docs/operations.md) | 运行、测试、部署、Redis/调度/存储、判题节点 | 改配置 / 环境 / 测试时 |
| [docs/frontend.md](docs/frontend.md) | 前端设计系统、布局、i18n 与质量门禁 | 改前端时必读 |
| [docs/fps-format.md](docs/fps-format.md) | FPS 题库交换格式、字段映射、标签扩展、导入/导出语义 | 改 FPS 导入/导出或做题库迁移时 |
| [docs/problem-formats.md](docs/problem-formats.md) | FPS / Polygon / Kattis-ICPC 题目包导入导出契约、安全限制 | 改题目包导入/导出或做题库迁移时 |

## 仓库结构

| 位置 | 内容 |
| --- | --- |
| `AGENTS.md` | AI 统·一入口（必读顺序 + 任务→文档映射 + 工作规则） |
| `docs/architecture.md` | 技术栈、分层架构、编码规范、安全与权限、AI 工作流 |
| `docs/contracts.md` | 数据模型、API 契约、错误码、所有权 / 可见性规则 |
| `docs/operations.md` | 运行、测试、部署、Redis/调度/存储、判题节点 |
| `docs/frontend.md` | 前端设计系统、布局、i18n 与质量门禁 |
| `docs/fps-format.md` | FPS 题库交换格式、标签扩展与导入/导出语义 |
| `docs/problem-formats.md` | Polygon / Kattis-ICPC 题目包契约与格式总览 |
| `docker/` | Docker Compose 编排（生产 `docker-compose.yml` 与判题节点 `docker-compose-node.yml`） |
| `src/backend` / `src/frontend-next` / `src/judge` | 后端 / 前端（shadcn-vue） / 判题节点 |

## 说明

- 当前阶段：**后端 users / files / problems / problem-sets / contests / judge / teams / orgs / community / admin 模块均已实现**（含 Alembic 迁移与集成测试；分层导入规则由 `src/backend/scripts/check_import_rules.py` 检查）；**前端为 `src/frontend-next`**（Vue 3 + shadcn-vue + Tailwind v4）：中后台统一应用壳（侧栏 / 命令面板 / 列表 URL 查询状态）、题库与出题向导、题单、比赛、团队、组织、社区、用户设置与管理后台均已迁移，直连真实后端 API，并建立 ESLint / Prettier / Vitest（含 i18n key 完整性）质量门禁。判题链路为「后端 gRPC 网关 + 判题节点双向流注册/心跳负载 + 维护循环兜底重调度」架构——后端进程不执行任何用户代码，本地由 `run-local.bat` 一键拉起。模块详情见 [docs/contracts.md](docs/contracts.md) §13。
- 沙箱执行环境首批支持 Python 3.12、C++17、Java 21。
- 本地一键脚本 `run-local.bat` 与 compose 均指向 `src/frontend-next`。
