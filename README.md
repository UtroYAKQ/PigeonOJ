<p align="center">
  <img src="src/frontend-next/public/brand/pigeon-mark.png" width="112" height="112" alt="PigeonOJ 鸽子标志" />
</p>

<h1 align="center">PigeonOJ</h1>

<p align="center">
  <strong>面向算法学习、团队训练与编程竞赛的在线评测平台</strong>
</p>

<p align="center">
  <a href="#平台功能">平台功能</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#生产部署">生产部署</a> ·
  <a href="#系统架构">系统架构</a> ·
  <a href="#开发文档">开发文档</a>
</p>

---

PigeonOJ 将题目管理、在线编程、自动评测和竞赛组织集成在同一平台。学习者可以按题单练习、运行自测并查看评测结果。教练和赛事组织者可以维护题库、安排团队训练，并按 ACM 或 IOI 赛制举办比赛。

**评测语言**　C++17 · Python 3.12 · Java 21 · PHP 8.3 · SQLite（[出题与判定规则](docs/contracts.md#10111-sqlite)）

## 平台功能

| 模块 | 主要能力 |
| --- | --- |
| 题库与题单 | 按标签筛选题目，编排专题题单，收藏题目并整理错题 |
| 在线评测 | 在浏览器中编辑代码、跨浏览器同步个人草稿、自定义输入进行自测，查看提交记录与各测试点结果 |
| 竞赛管理 | 举办公开或团队比赛，配置 ACM / IOI 计分规则，赛前测试提交，管理榜单封榜与解冻，赛后预约虚拟比赛、分享链接邀请参赛并回放历史榜单 |
| 组织与团队 | 管理成员与角色、维护组织题库和预设题单；在团队题单、作业及比赛中直接编排有权使用的题目，查看成员成绩和提交 |
| 出题与验题 | 管理测试数据、邀请验题、配置特殊评测程序（SPJ），导入和导出题目包 |
| 社区与运维 | 发布题解、参与讨论、通过信箱接收评论提醒、私信、团队申请及审批提醒、举报反馈和系统通知，查看判题节点、提交队列和系统运行状态，集中管理存储资源 |

题目包支持 FPS、Polygon 和 Kattis / ICPC 格式。各格式的版本、导入范围和导出规则见[题目包交换规范](docs/problem-formats.md)。

## 快速开始

### Windows 本地运行

准备好 Python 3.12、Node.js 22（含 npm）和 Docker Desktop，启动 Docker 并切换至 Linux 容器模式。

1. 在仓库根目录双击 [`run-local.bat`](run-local.bat)。首次运行会安装依赖、构建判题节点镜像、执行数据库迁移并初始化演示账号。
2. 等待前后端和判题节点启动，访问 [http://localhost:5173](http://localhost:5173)。后端默认监听 8000 端口，可通过 `SERVER_PORT` 调整。
3. 结束开发时运行 [`stop-local.bat`](stop-local.bat)，停止前端、后端和本地判题节点。

> 本地脚本会先清理占用前后端端口的监听进程。启动前请确认这些端口没有被其他服务使用。

其他环境或需要单独启动各组件时，请参阅[手动运行指南](docs/operations.md#12-手动运行)。

## 生产部署

### 单机一键安装（Linux）

在全新的 Linux 主机（推荐 8 GiB 以上内存、cgroup v2、rootful Docker Engine、Compose v2.24.4+、Python 3.9+）下载或克隆本仓库，进入仓库后运行：

```bash
bash install.sh
```

默认使用检测到的服务器 IPv4 和 8080 端口，**域名选填**。安装器自动生成独立凭据、初始化数据库、创建管理员、启动平台和同机判题节点，并验证实际 isolate 编译运行、Web/API 和判题心跳。已有 `.env` 或安装不会被覆盖；仅首次安装，升级请参阅手动部署说明。

```bash
# 可信局域网使用指定 IP 和端口
bash install.sh --origin http://192.168.1.10:8080 --port 8080
# 已有 TLS 反向代理，Web 容器只绑定回环
bash install.sh --origin https://oj.example.org --port 8080
```

公网正式使用请配置 HTTPS；本脚本不安装 Docker、不自动注册域名或签发证书。Windows Server 使用 Linux 虚拟机再运行同一脚本。恢复失败安装、持久化数据和停止服务见[单机安装指南](docs/operations.md#单机一键安装)。

### 手动部署（平台与独立判题节点）

平台服务和判题节点分别通过 Docker Compose 部署。以下命令均在仓库根目录执行。

### 1. 配置并启动平台

首次部署使用 RustFS。已有 MinIO 部署请保留原 `.env` 和 Compose 项目名，切换前按[对象存储迁移指南](docs/operations.md#7-s3-对象存储)完成复制和校验。

首次部署时，将 [`.env.example`](.env.example) 复制为 `.env`。将 `ENVIRONMENT` 设为 `production`，配置主密钥、允许访问的前端来源、数据库凭证以及 `S3_ACCESS_KEY`、`S3_SECRET_KEY`。上线前请核对[生产检查清单](docs/operations.md#10-生产检查清单)。

| 变量 | 用途 |
| --- | --- |
| `API_WORKERS` | API 工作进程数，默认 4。调整前请核算[数据库连接预算](docs/operations.md#2-docker-部署) |
| `JUDGE_INTERNAL_TOKEN` | API、网关和调度器共用的内部凭证。使用至少 32 位可打印 ASCII 随机字符，与主密钥和节点令牌分开设置 |
| `JUDGE_GATEWAY_TOKENS` | 允许判题节点注册的令牌列表，多个令牌用逗号分隔。留空时不启动节点监听端口 |

```bash
docker compose --env-file .env -f docker/docker-compose.yml up -d --build
docker compose --env-file .env -f docker/docker-compose.yml ps -a
```

确认 `migrate` 以退出码 0 完成，常驻服务状态正常。前端默认通过宿主机的 8080 端口提供访问。

### 2. 接入判题节点

将 [`.env.node.example`](.env.node.example) 复制为 `.env.node`，设置节点可访问的网关地址，并将 `SERVER_TOKEN` 设为平台允许的一个节点令牌。跨主机部署时，请先阅读[判题节点组网与 TLS 配置](docs/operations.md#3-判题节点)。

```bash
docker compose --env-file .env.node --project-directory . -f docker/docker-compose-node.yml up -d --build
```

在管理后台确认节点在线，再提交一道已有测试数据的题目，验证从提交到结果回写的完整流程。

## 系统架构

前端使用 Vue 3、Pinia、Tailwind CSS 和 CodeMirror 6。后端基于 FastAPI、SQLAlchemy 和 Alembic，生产环境将 HTTP 请求、判题派发和后台调度分开运行。

| 组件 | 默认规模 | 职责 |
| --- | --- | --- |
| API | 4 个 Worker | 处理请求、校验权限、保存提交并通知网关 |
| 判题网关 | 1 个实例 | 维护节点双向 gRPC 连接，按可用容量派发任务并回写结果 |
| 后台调度器 | 1 个实例 | 推进比赛状态、采样系统状态、汇总各 Worker 的请求指标 |
| 判题节点 | 按需部署 | 在 isolate 沙箱中编译和运行用户代码 |

PostgreSQL 保存提交及评测结果，Redis 负责缓存与派发通知，S3 兼容对象存储保存测试数据和上传文件。正式提交先写入数据库，网关收到通知后认领任务。即使通知丢失，网关也会定期扫描待评测的提交。

**用户代码仅在判题节点的 isolate 沙箱内执行。** 增加 API Worker 可以扩展 HTTP 请求处理能力。需要同时评测更多提交时，应根据 CPU 和内存余量调整节点容量或增加判题节点。

## 开发文档

| 文档 | 内容 |
| --- | --- |
| [架构与编码规范](docs/architecture.md) | 技术选型、模块边界、权限模型与沙箱安全 |
| [数据模型与 API 契约](docs/contracts.md) | 数据表、接口、错误码与业务规则 |
| [运行与维护](docs/operations.md) | 环境配置、部署、测试、监控与故障排查 |
| [前端设计规范](docs/frontend.md) | 设计系统、布局、国际化与质量检查 |
| [题目包交换规范](docs/problem-formats.md) · [FPS 格式说明](docs/fps-format.md) | 题目迁移、字段映射与格式兼容性 |

### 源码导航

[后端服务](src/backend/) · [Web 前端](src/frontend-next/) · [判题节点](src/judge/) · [gRPC 协议](protos/) · [部署配置](docker/) · [项目开发指南](AGENTS.md)

修改接口、数据模型、运行配置或命令时，请同步更新相关文档，并按[测试指南](docs/operations.md#9-测试)验证变更。
