# 运行、测试与运维

> 如何运行、测试、部署；基础设施约定（Redis、调度、对象存储）。涉及配置或发布变更时读本文件。
> 沙箱执行细节见 `contracts.md` §10.11，此处只讲部署约束。

## 1. 本地运行

### 1.1 一键启动（Windows）

双击 `run-local.bat`：自动启动 PostgreSQL / S3 / Redis 容器，检测并安装缺失依赖（`pip install -r requirements.txt` / `npm install`），判题节点镜像缺失时才构建（已有则复用），在独立窗口启动 1 个本地节点（`compose up`，日志可见，无需手工 `--env-file`），执行数据库迁移与演示账号引导，随后弹出后端与前端（5173）窗口。

后端端口取配置链（进程环境变量 > `.env` 的 `SERVER_PORT` > `backend.toml` `[server] port`，默认 8000），脚本据此导出供 vite 代理联动。

**启动前自清理**：`run.py` 以 uvicorn `--reload` 运行，直接关闭窗口时 worker 子进程可能成为孤儿继续占用端口。脚本在启动前后端前先按端口（`SERVER_PORT` / 5173）清理 LISTENING 残留进程，**重复运行脚本即等价于重启**。

> ⚠️ `run-local.bat` 当前 `cd src\frontend`（旧工程），而 `docker/docker-compose.yml` 已切 `src/frontend-next`。用一键脚本做前端开发需先把脚本路径改为 `src\frontend-next`。

**停止服务**：双击 `stop-local.bat`——按端口结束后端与前端、`docker compose down` 判题节点容器（镜像保留）。关窗口可能留下孤儿 reload worker，不是可靠停止手段。

### 1.1.1 本地对象存储与导入排查

`run-local.bat` 安装后端依赖后运行 `python -m scripts.start_local_storage`。默认使用回环地址 9000，优先复用原 `pigeonoj-minio`，其次复用 `pigeonoj-rustfs`。全新环境启动 RustFS，卷名 `rustfsdata`。仅剩原 MinIO 卷时先恢复旧容器，脚本会停止以免连到空桶。指定 `S3_PROVIDER=external` 或非默认主机、端口时，仅检查已有端点。旧服务与演练实例并行时请指定 external 和实际端口。

FPS / Polygon / Kattis-ICPC 的测试点、SPJ 和图片依赖 S3。导入前预检端点（TCP 超时 2 秒）和桶，失败返回 1001。遇到连接拒绝，先用 `docker ps` 确认服务与端口，再检查凭证、区域、HTTPS 和桶名。在 `src/backend` 目录用根虚拟环境执行 `python -m scripts.check_storage` 可重试预检。只读排查时设置 `S3_AUTO_CREATE_BUCKET=false`，避免创建新桶。

### 1.2 手动运行

依赖：Python 3.12+、Node 20+、本地 PostgreSQL / Redis / S3。

**后端虚拟环境（必须）**：统一使用**仓库根目录 `.venv`**（已入 `.gitignore`）。不存在就创建，存在就直接用；所有后端命令（运行 / alembic / pytest / 脚本）一律走该解释器，**不装进全局 Python**。

```bash
# 无 .venv 时
python -m venv .venv
.venv/Scripts/python -m pip install -r src/backend/requirements.txt -r src/backend/requirements-dev.txt

# 有 .venv 时（Git Bash）
source .venv/Scripts/activate
# 或免激活直接调用
.venv/Scripts/python src/backend/scripts/check_import_rules.py
```

```bash
# 后端（判题 gRPC 网关 :50051 与维护循环随应用启动）
cd src/backend && ../../.venv/Scripts/python -m alembic upgrade head && ../../.venv/Scripts/python run.py

# 前端
cd src/frontend-next && npm install && npm run dev
```

- 后端 `http://localhost:8000`（API `/api/v1`，端口可经 `SERVER_PORT` 覆盖）
- 前端 `http://localhost:5173`（vite 代理 `/api` 到后端，代理目标读 `SERVER_PORT`，默认 8000）
- `vue-tsc -b` 产物重定向到 `node_modules/.vite-config/`

## 2. Docker 部署

### 单机一键安装

此安装器仅面向**新安装**，不升级旧平台、不覆盖已有 `.env`、卷或 Compose 项目，不修改宿主机防火墙/反向代理，也不安装系统级 Docker。支持 Ubuntu/Debian 等 Linux 发行版；需要 rootful Docker Engine（Linux、cgroup v2）、Compose v2.24.4+、Python 3.9+，推荐至少 8 GiB 内存、充足磁盘与稳定镜像/依赖下载网络。低于约 4 GiB 不建议构建整套服务；内存不足建议配置 swap。Windows Server 可在 Hyper-V 或其他 Linux VM 上运行同一脚本。请勿与其他活跃 isolate 判题节点共享宿主机 box ID 范围。

在干净的仓库根目录执行：

```bash
bash install.sh
# 只在本机或可信局域网体验，无须域名
bash install.sh --origin http://localhost:8080
bash install.sh --origin http://192.168.1.10:8080 --port 8080
# 反代已配置时可使用 HTTPS 域名，默认只监听回环
bash install.sh --origin https://oj.example.org --port 8080 --bind 127.0.0.1
```

默认探测本机 IPv4；公网 IP 经 NAT 时请手动输入真实访问源。指定 `--origin` 是站点完整访问源（不是 Docker 内部地址），`--port` 是实际宿主机端口。HTTPS 域名模式需自己设置 DNS、证书及反向代理至 `127.0.0.1:<port>`，安装器只验证本地 Web 入口，不自动证明公网 DNS、证书生效。HTTP 仅建议本地/可信内网使用。

安装器使用固定项目 `pigeonoj-single` 及 `docker-compose-single.yml` 叠加现有平台编排，判题节点仍复用原隔离配置（同机 `gateway:50051`，1 个任务并发、1 个测试点并行、4 GiB 节点内存），只有 Web 对宿主机发布端口，其余使用 Compose 内网。PostgreSQL、Redis、RustFS、节点工作区与缓存全部为持久化命名卷，凭据随机生成到权限 600 的 `.env`；管理员密码不写入 `.env`，以交互输入及容器 stdin 传入已有管理员引导逻辑。不会创建固定演示账号。先完整迁移、通过真实 isolate C++17 编译执行 smoke、引导管理员再启动 Web；只有 API、首页和节点新鲜心跳验证通过才显示“安装完成”。

如果首次安装中途失败，先检查 Docker 及下列日志，再使用 `bash install.sh --resume` 保留原 `.env`、项目及数据继续（管理员已存在时不重置密码）。修改过配置或已完成的安装不允许自动 resume，需按正常维护流程处理。严禁拿新安装器覆盖现有站点或使用 `down -v` 清除卷。

```bash
# 以下均在该安装的原仓库根执行；保留相同项目名与 .env
docker compose --env-file .env -p pigeonoj-single -f docker/docker-compose.yml -f docker/docker-compose-single.yml ps -a
docker compose --env-file .env -p pigeonoj-single -f docker/docker-compose.yml -f docker/docker-compose-single.yml logs --tail=100 migrate backend gateway judge-node
docker compose --env-file .env -p pigeonoj-single -f docker/docker-compose.yml -f docker/docker-compose-single.yml stop
docker compose --env-file .env -p pigeonoj-single -f docker/docker-compose.yml -f docker/docker-compose-single.yml start db redis rustfs backend gateway scheduler frontend judge-node
```

配置和卷需纳入常规备份；站点访问源/端口需改动时，请同步更新 `.env` 中 `CORS_ORIGINS`、`STORAGE_PUBLIC_ORIGINS`（保留仍合法的旧站点别名）及 Web 端口/绑定，并按维护流程重建相关容器，而非重跑首次安装器。测试命令：`python -m unittest scripts.test_install_single -v`；`python docker/check_compose.py`（要求 Docker Compose v2）。

### 手动部署


使用支持 `include` 的 Docker Compose。首次部署复制 `.env.example` 为 `.env`，填写 `S3_ACCESS_KEY` 和 `S3_SECRET_KEY`。已有部署保留原配置，新增 `JUDGE_INTERNAL_TOKEN`，可在仓库根目录执行 `.venv/Scripts/python -c "import secrets; print(secrets.token_hex(32))"` 生成。三个服务共享此值，与节点令牌和主密钥各自独立。生产设置 `ENVIRONMENT=production`、随机 `SECRET_KEY`、明确的 CORS 来源、数据库和对象存储凭证、`JUDGE_GATEWAY_TOKENS`。不要提交实际凭证。

- Compose 由 migrate 构建共用后端镜像，先运行 `python -m scripts.check_storage` 检查 S3 端点和桶，再执行一次 `alembic upgrade head`，成功后启动 backend、gateway、scheduler。旧版升级时先停止旧一体化 backend，释放 50051，再启动全套服务。保留数据库卷。
- backend 默认 4 个 Uvicorn Worker。调整 `API_WORKERS` 后重新执行下方 up 命令。gateway、scheduler 均保持 1 个实例。分进程手动启动时分别设置 `BACKEND_ROLE`，api 使用 `uvicorn app:app --workers 4`，其余两者使用 `python run_background.py`。本地 `run.py` 默认 all，保持单进程热重载。
- 网关 50051 供判题节点，50052 只在 Compose 内网提供明文内部 RPC，禁止向宿主发布或转发公网。后台健康检查每 10 秒检查各自事件循环心跳（20 秒过期），API 检查 HTTP 和依赖 TCP；用 `docker compose --env-file .env -f docker/docker-compose.yml ps -a` 检查 migrate 退出码 0 和常驻服务健康状态。
- 默认数据库连接上限合计 4 × (5 + 5) + (10 + 10) + (3 + 2) = 65。扩容时按实际进程数重算，给迁移和管理会话预留余量。已有环境若显式设置了 20 + 30 的单进程连接池，升级前调低。

```bash
# 生产（后端 + 前端 + 基础设施）
# ⚠️ --env-file 必须加：compose 的 ${VAR} 插值只认 compose 文件同目录的 .env
docker compose --env-file .env -f docker/docker-compose.yml up -d --build

# 判题节点镜像（默认使用 Ubuntu 原源和 PyPI，可通过 --build-arg APT_MIRROR=... 和 --build-arg NODE_PYPI_INDEX=... 切换）
docker build -t pigeonoj/judge-node src/judge

# 判题节点容器（.env.node.example → .env.node，填 SERVER_HOST + SERVER_GRPC_PORT 或整体 SERVER_ADDRESS）
docker compose --env-file .env.node --project-directory . -f docker/docker-compose-node.yml up -d --build
```

### 最低资源要求

- compose 顶层 `name: pigeonoj`，卷名 `pigeonoj_pgdata` 等
- 各服务 `mem_limit`：db 1g / redis 256m / RustFS 1g（旧 MinIO 384m） / backend 2g / gateway 1g / scheduler 512m / frontend 64m / 节点 `JUDGE_NODE_MEM_LIMIT`（默认 6g）
- PostgreSQL 启动参数随容器内存调整：`shared_buffers=256MB`、`effective_cache_size=768MB`、`work_mem=8MB`、`maintenance_work_mem=64MB`；内存更小时按比例下调，不要超过容器 `mem_limit` 的 25%（`shared_buffers`）
- 前端构建（vue-tsc + vite）建议 ≥2GB 内存 + ≥1GB swap；小内存注入：`docker compose build --build-arg NODE_OPTIONS=--max-old-space-size=1536 frontend`
- Docker Hub 不可达时配置 `/etc/docker/daemon.json` 镜像加速器

### 部署拓扑

| 形态 | 适用 | 端口 |
| --- | --- | --- |
| 边缘代理（推荐生产） | 宿主机 nginx / Caddy | 前端 8080、网关回环 50051 |
| 无反代部署 | 内网 / 快速验证 | 前端可改绑 `"80:80"`；私网直连在 `.env` 设置 `JUDGE_GRPC_PUBLISH_HOST` 为主站私网 IP |

### 真实客户端 IP

反代场景下 uvicorn 以 `--proxy-headers --forwarded-allow-ips="*"` 启动（仅 compose 内网可达）。应用层从 `X-Forwarded-For` 取**左起第一个公网地址**（伪造值只能污染私有段左侧），全私有段取最左合法值，再回退 `X-Real-IP`、直连 peer（`app/utils/request_meta.py` 的 `resolve_client_ip`，中间件与 auth 路由统一走此函数）。

## 3. 判题节点

升级 SQLite 支持时在仓库根目录执行 `docker build -t pigeonoj/judge-node src/judge` 并重建节点容器。先升级节点，再用仓库虚拟环境在 `src/backend` 执行 `python -m alembic upgrade head` 至 0078，更新 API、网关、调度器和前端。0077 创建 SQLite 语言配置及标准库引用，0078 将存量常规题设为 default。网关仅向声明支持 SQLite 的节点投递该语言。节点无需安装 SQLite CLI。运行时使用相同镜像版本，避免 SQLite 版本差异影响输出。

**PHP 8.3 CLI 滚动升级**：仅支持普通 stdin/stdout 判题，不包含 Web、FPM 或 Composer。先构建新版判题镜像，在 Linux/cgroup v2 节点运行 PHP 的 isolate 集成测试（`ISOLATE_INTEGRATION=1 python3.12 -m pytest -q test_isolate_integration.py -k php`）；滚动重启至少一个安装了 `/usr/bin/php8.3` 的节点。再升级 API、网关和调度器，执行 Alembic 迁移到 head（含 `0079_php_cli`），最后更新前端。普通默认题（含存量）会自动提供 PHP 8.3；仅 SQLite 的题和显式自选语言列表保持原设置。已完成 PHP 节点与 0079_php_cli 迁移的环境，此默认范围调整不需要重新构建节点镜像或运行新的数据库迁移。旧节点未声明能力，不会收到 PHP 正式作业、验题或自测；兼容节点繁忙时不会把 PHP 作业转给旧节点。

PHP 默认时间/内存倍率为 2×/2×，内存下限 64 MiB；这是可调整的起始值，不是性能基准测试结论。建议用实际比赛题试跑后校准。

系统配置 → 沙箱 → 语言基准比例可单独调整每种语言下一次派发的时间和内存倍率。系统基准固定为 1×，已运行的任务沿用原限制。

**0086 配置迁移**：先备份 PostgreSQL，安排 API、网关、调度器与迁移一起切换（旧版进程仍读旧表，不能与新版长期混跑）。迁移在一个事务内将所有语言行写入 `sandbox.languages` 后删除原表；非法存量值或同名配置冲突会中止，不会生成默认值替代。旧配置没有修改人，迁移保留空值和有效的最近修改时间；之后通过倍率弹窗实际修改才记录管理员。退回 0085 前先停新进程，降级脚本按当前 JSON 恢复各语言的配置、ID 和时间；旧表没有修改人列，若需保留升级后的修改人请使用备份。前端与后台都应使用配套发布版本，判题节点无协议变动，无需更换节点镜像。

**NFC 密码升级**：数据库字段保持 VARCHAR(255)，无需迁移。升级所有处理认证的 API 进程后再部署前端并开放注册、改密、重置及账号初始化；混跑旧 API 会导致新写入的 `$nfc$` 哈希无法验证。首次新密码写入后，不得退回不识别版本标记的后端；需要回退其他改动时保留新版密码验证逻辑。历史无标记哈希不修改。

判题节点容器安装开发依赖后，在 /opt/judge-node 执行 `ISOLATE_INTEGRATION=1 python3 -m pytest -q test_sqlite.py` 测试隔离、结构、数据、输出顺序与错误分类。正式 SQL 与初始化 SQL 均只在 isolate 内执行。

- **后端进程不执行任何用户代码**；执行只发生在 `pigeonoj/judge-node` 容器内，后端仅提供 gRPC 网关（`:50051`）
- 容器内存上限 `JUDGE_NODE_MEM_LIMIT`（默认 6g）按 `CAPACITY × (CASE_PARALLEL + 1) × 单个 box 峰值` 估算并留余量。默认按 2 × 5 × 512 MiB 加 1 GiB 估算。需按语言倍率、编译峰值和实机并发压测调整，否则 cgroup v2 嵌套下并发 box 会触发容器级 OOM（可能连 daemon 一起杀）
- 同 Docker 网络用 `gateway:50051`；经公网用 HTTPS 443（边缘 Nginx 按 `/pigeonoj.judge.v1.JudgeGateway/` 转发，节点设置 `SERVER_TLS=true`）或加密隧道。默认宿主机只监听 `127.0.0.1:50051`。
- 跨服务器私网直连：主站 `.env` 设置 `JUDGE_GRPC_PUBLISH_HOST` 为该主站的私网 IP，新节点设置 `SERVER_ADDRESS=<主站私网IP>:50051`，并在网络防火墙或安全组只允许可信节点访问。应用主站设置用 `docker compose --env-file .env -f docker/docker-compose.yml up -d --no-deps gateway`，会短暂重建判题网关。注册令牌不是加密，不要把明文 50051 发布到公网；50052 仍仅用于 Compose 内网。
- **需要 `privileged: true` 且 `cgroup: host`**（= `--cgroupns=host`）：isolate 要在 `/sys/fs/cgroup/isolate` 下建 box 子组并写 `memory.max`。私有 cgroup namespace 下容器根 cgroup 被 init 进程占用，写 `subtree_control` 报 EBUSY，isolate 随即报 `Cannot set .../cgroup.procs: Operation not supported`。宿主机需 cgroup v2（`/sys/fs/cgroup/cgroup.controllers` 存在），否则节点启动即失败而非降级。入口 `docker-entrypoint.sh` 建 `cg_root` 并在父层级与 isolate 根上委派 `memory` / `pids` / `cpu`。判题 gRPC 仍只出站
- 可选本机管理页（默认 `127.0.0.1:18080`，容器内 `0.0.0.0` 但 compose 只映射宿主机回环）：改网关地址 / 令牌、TCP 探测、容量与并行度；`JUDGE_ADMIN_PORT=0` 关闭服务（Compose 可能分配临时回环端口，但容器内无监听）。非零时该值指定宿主端口，容器固定 18080；token 掩码返回；写入 `/cache/node.runtime.toml`（挂载卷），**优先于** compose 环境变量，容器重建后保留
- 镜像多阶段构建：`ISOLATE_VERSION` 编译 isolate 后丢弃 build-essential / git / libcap-dev；运行时仅保留 g++ / JDK / Python / libcap2
- 镜像内置 C++ 预编译头 `/usr/local/lib/cxx-pch`（约 97MB）：isolate 默认只读挂载 `/usr`，沙箱内同路径可见，编译命令以 `-I` 命中；`bits/stdc++.h` 编译实测 1.27s → 0.27s。PCH 与 `-std=c++17 -O2` 绑定，改 C++ 编译参数须同步重建该层，否则 GCC 静默回退（只丢收益，不影响正确性）
- GitHub 不可达时构建节点镜像需带镜像代理：`docker build --build-arg GH_MIRROR=https://gh-proxy.com/https://github.com/ -t pigeonoj/judge-node src/judge`
- 节点参数：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `JUDGE_NODE_CAPACITY` | — | 同时受理作业数 |
| `JUDGE_CASE_PARALLEL` | 4 | IOI / 练习 / 验题同作业并行测试点数；ACM `stop_on_failure` 仍串行 |
| `JUDGE_ISOLATE_BOX_POOL` | 10 | 启动时预建 box 池（最多 8 路并行 `--init`），热路径只跑 `--run`；建议 ≥ `CAPACITY × (CASE_PARALLEL + 1)` |
| `JUDGE_ISOLATE_BOX_ID_BASE` | — | 同机跑多节点进程时错开 box-id 区间 |
| `JUDGE_ISOLATE_ACQUIRE_TIMEOUT` | 60s | 等不到空闲 box 即报 `system_error`，避免线程挂到网关 5min 判死 |
| `JUDGE_CACHE_MAX_MB` | 512 | `/cache` 上限，定时按 LRU 回收（判题中目录保护） |

- SPJ 二进制缓存：同一 `problem_id + data_version` 的 `spj.cpp` 只编译一次，产物 `spj.bin` 落在题目 `/cache` 目录并随 LRU 回收；`spj.cpp` mtime 更新会自动失效重编

- 并发度与 CPU：`CAPACITY × CASE_PARALLEL` 不应超过容器可用 CPU 核数；超卖会让程序争抢 CPU、推高 wall 时间，可能把 AC 误判为 TLE（启动校验并告警，不阻断）
- 数据拉取独立限流：节点缓存未命中时在独立信号量内下载（容量未占），避免同题大包/首次拉取让判题槽位空转
- gRPC 收发上限 128MB（网关与节点 channel 对齐）；测试点 ≤8MB，FetchProblemData 按 1MB 分块、服务端并发 ≤4；JudgeResult 不再携带逐点 stdout（自测 RunCodeResult 除外），避免 5MB×N 逼近上限
- **派发令牌升级顺序**：`SubmitJob.dispatch_token` / `JudgeResult.dispatch_token` 为新增协议字段。先升级判题节点（新节点对旧后端下发的空令牌照常回传，旧后端忽略），再升级后端并执行 `0050_submission_dispatch_token` 迁移；旧节点不带令牌，新后端会按“过期结果”拒绝，必须两端同时具备新代码

## 4. 后端配置

配置主文件 `src/backend/backend.toml`，`app/settings/config.py` 只负责加载。优先级：进程环境变量 → `.env` → `backend.toml`。TOML 分段拍平为下划线字段（`[s3] endpoint` → `S3_ENDPOINT`）；`.env` 仅放需要覆盖的项。

### 环境变量

| 变量 | 说明 | 示例 |
| --- | --- | --- |
| `ENVIRONMENT` | 运行环境 | `development` / `production` |
| `SECRET_KEY` | 会话 / 加密主密钥（生产必改） | 随机长字符串 |
| `LOG_LEVEL` | 日志级别 | `INFO` |
| `SERVER_PORT` | 后端 HTTP 端口（本地；生产容器 CMD 固定 8000） | `8000` |
| `POSTGRES_USER/PASSWORD/DB` | PostgreSQL（仅 compose 基础设施） | `pigeonoj` |
| `DATABASE_URL` | PostgreSQL 连接串 | `postgresql+asyncpg://pigeonoj:pigeonoj@localhost:5432/pigeonoj` |
| `BACKEND_ROLE` / `API_WORKERS` | all、api、gateway、scheduler；Worker 数仅 Compose 读取 | 本地 all / Compose 4 |
| `RUN_MIGRATIONS` | 容器入口自动迁移，Compose 关闭并由 migrate 单独执行 | 单容器 1 / Compose 0 |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | 每进程常驻 / 溢出上限 | 本地 20 / 30，Compose API 5 / 5 |
| `GATEWAY_DB_POOL_SIZE` / `GATEWAY_DB_MAX_OVERFLOW` | Compose 网关常驻 / 溢出 | 10 / 10 |
| `SCHEDULER_DB_POOL_SIZE` / `SCHEDULER_DB_MAX_OVERFLOW` | Compose 调度器常驻 / 溢出 | 3 / 2 |
| `JUDGE_INTERNAL_TOKEN` | 分进程必填，独立随机令牌，至少 32 位可打印 ASCII | 无默认值 |
| `JUDGE_INTERNAL_BIND` / `JUDGE_INTERNAL_TARGET` | 内部 RPC 监听地址 / 客户端目标 | Compose 自动注入 `0.0.0.0:50052` / `gateway:50052` |
| `REDIS_URL` | Redis 连接串 | `redis://localhost:6379/0` |
| `S3_PROVIDER` | Compose 服务选择，取 rustfs、minio 或 external | 新模板 rustfs，未设置时 Compose 沿用 minio |
| `S3_ENDPOINT` | 主机名或 IP，可带端口，不含协议和路径。内置 Compose 服务保持注释 | 本机 localhost:9000，Compose 内置服务名:9000 |
| `S3_ACCESS_KEY` / `S3_SECRET_KEY` | 服务访问凭证，内置 RustFS 必填 | 仅本机开发使用 TOML 占位值 |
| `S3_BUCKET` | PigeonOJ 独占的私有桶 | pigeonoj |
| `S3_SECURE` | HTTPS，外部端点建议开启，省略端口时 HTTPS 用 443、HTTP 用 80 | false |
| `S3_REGION` | SigV4 签名区域 | us-east-1 |
| `S3_ADDRESSING_STYLE` | path、virtual 或 auto | path |
| `S3_AUTO_CREATE_BUCKET` | 首次预检或写入时允许创建不存在的桶。生产建议预建后关闭 | true |
| `JUDGE_GATEWAY_TOKENS` | 节点注册令牌（逗号分隔）；为空网关不启动 | — |
| `JUDGE_GRPC_HOST/PORT` | 网关进程监听地址 / 端口 | `0.0.0.0` / `50051` |
| `JUDGE_GRPC_PUBLISH_HOST` | Compose 将节点 gRPC 端口发布到的宿主机地址，不改变容器内监听，映射两端均使用 JUDGE_GRPC_PORT，修改后同步节点与反代，避开 50052 | `127.0.0.1` |
| `TEST_REDIS_URL` | pytest 专用 Redis，仅从进程环境读取 | `redis://localhost:6379/15` |
| `TEST_DATABASE_URL` | 专用测试库连接串，库名以 _test 结尾 | `postgresql+asyncpg://...@localhost:5432/pigeonoj_test` |
| `BOOTSTRAP_ADMIN_EMAIL/PASSWORD` | 初始管理员引导 | `admin@example.com` |

> CORS 来源在 `backend.toml` `[cors] origins`；环境变量覆盖时为 JSON 数组。
> 判题节点自身配置见 `.env.node.example`，不属于后端环境变量。

## 5. Redis 约定

### Key 清单

| Key | 说明 | TTL |
| --- | --- | --- |
| `inbox:send:<user_id>` | 每位发件人共用的私信发送冷却，SET NX | 1 秒 |
| `team:invite:<token>` | 团队邀请链接 → {team_id} | 链接有效期 |
| `verify_invite:{token}` | 验题邀请链接 → {"problem_id": "..."} | 有效期（发起时指定小时数） |
| `session:<token>` | 会话热点缓存 | 会话有效期 |
| `session:active:<token>` | 会话活跃回写节流（失败释放本次标记；在线判定窗口另为 5 分钟） | 30 秒 |
| `user:snapshot:<user_id>` | 认证用户资料 / 状态最小快照（只读；不含密码，封禁 / 解封 / 注销 / 资料变更主动失效） | 15 秒 |
| `email:code:<email>:<purpose>` | 邮箱验证码 + 错误计数 | 验证码有效期 |
| `email:resend:<email>:<purpose>` | 验证码重发间隔计数 | 重发间隔 |
| `rank:contest:<id>:replay:<cutoff>` | 虚拟参赛回放，按原赛截止时间戳共享，仅存正式成绩，虚拟参赛者及昵称在读取后合并 | 60s |
| `rank:contest:<id>:live` | 实时榜读缓存（权威在 `contest_rankings`；只存成绩/格子，昵称等展示字段读时按当前资料补齐） | 进行中 20s / 完赛 5min；旧版永久终榜在首次读取时废弃重算 |
| `rank:contest:<id>:frozen` | 封榜快照缓存（权威在 `contest_board_snapshots`） | 24h |
| `rank:contest:<id>:live:lock` | 实时榜缓存重建互斥锁（防击穿） | 10s |
| `login:fail:<email>` | 登录失败计数（超次落库短时冻结） | 15 分钟 |
| `sandbox:node:<id>` | 判题节点运行时状态 | 心跳周期（过期视为离线） |
| `judge:cooldown:<user_id>:<problem_id>` | 提交冷却 | 冷却时长 |
| `judge:selftest:<user_id>:<problem_id>` | 用户自测冷却 | 复用冷却配置 |
| `judge:requeue:<submission_id>` | 维护循环重派互斥锁（失败 5s / 成功升级 300s 在途保护） | 5s / 300s |
| `judge:attempts:<submission_id>` | 断线 / judging 超时回收次数；满 3 次转 system_error | 1 小时 |
| `upload:rate:<kind>:<user_id>` | 上传固定窗口计数（kind = avatar / image / site_logo） | 1 小时 |
| `social:rate:<kind>:<user_id>` | 社交操作固定窗口计数（kind = follow / search） | 60 秒 |

### 缓存一致性

- 会话、邀请链接、判题节点状态为 Redis 唯一事实来源，不落库
- 用户快照仅用于认证读路径；写路径（资料 / 改密 / 换绑 / 封禁 / 注销）必须回源 DB，变更后主动失效 key，Redis 异常由 15s TTL 兜底
- 榜单以 `contest_rankings` 为权威，Redis 仅读缓存；写路径（判题回写、自动封榜、手动解冻）主动失效，且判题回写 / 封榜 / 解冻在 **DB commit 后**补删对应 key（消除「先删缓存后提交」窗口内并发读回填旧榜单；判题回写失效 live/frozen，封榜 / 解冻失效双 key）；Redis 异常时读写降级直查数据库，分级 TTL 兜底最终一致（进行中 TTL 大于前端 15s 轮询间隔，令轮询命中缓存）
- 全局判题并发上限由网关注册表在内存统计（节点 in-flight 之和），不占 Redis；`sandbox.judge_concurrency` 建议 ≈ 全部节点 capacity 之和，低于实际容量会让提交无谓地停在 pending，高于容量则由节点侧排队兜底

## 6. 后台调度

开发 all 合并运行。生产由 gateway 运行判题与节点相关循环，scheduler 运行比赛推进与系统采样，不承担对象永久删除或测试点历史修剪。每个 API Worker 独立写审计日志、同步请求统计。普通配置共享 Redis `system:config:v1:<category>`，包括实际派题/自测在内均优先读 Redis；缓存缺失、不可用或语言数据损坏时按域查询 PostgreSQL。保存流程先提交数据库，再用带期限的唯一标记同步最新快照，阻止旧读取/慢写覆盖新缓存。若数据库已提交而 Redis 未确认同步，不要盲目回滚：恢复 Redis 后重新保存相同配置即可重试；缓存原始硬 TTL 为 30 秒、命中不续期。手工改库不会自动同步，维护操作须遵循提交后刷新顺序或等待 TTL。

- Redis 频道 `judge:notify` 只传已提交的 ID，订阅启动与重连时补扫。发布失败由 30s 巡检兜底。Pub/Sub 不按 Redis DB 编号隔离，独立环境宜用独立 Redis。
- `system:requests:<worker UUID>` 每 5s 覆盖当前进程的秒桶和延迟样本，TTL 300s；调度器过滤窗口外数据，合并最近 10000 条样本。进程突然退出可能少计最后 5s。
- 多进程回归使用隔离测试库与 Redis DB，在根目录执行 `.venv/Scripts/python -m pytest src/backend/tests/test_judge_dispatch.py src/backend/tests/test_judge_selftest.py src/backend/tests/test_system_status.py`。独立网关测试通过真实 gRPC 模拟节点响应，不执行用户代码。

| 机制 | 说明 |
| --- | --- |
| gRPC 网关派发 | 按任务数最少优先选节点（跳过上行消息超时的僵死节点），投递前复核容量；原子认领后沿双向流推送；投递失败立即回滚 pending，无在线节点保持 pending |
| 网关维护循环 | pending 不设滞留门槛（有空位即派），只取提交 id 并按在线节点空闲容量限制单轮派发；节点容量释放 / 注册 / 重连即踢醒巡检，30s 周期兜底；judging 超时（5min）复位重派、断线节点 in-flight 回收；结果令牌校验通过即释放 in-flight，落库转后台受控并发（4） |
| 请求日志批量写 | 中间件响应后入有界进程队列，单写协程按 100 条 / 200ms 批量 commit；队列满时丢 GET 日志，写操作 / 异常兜底直写，优雅关闭 drain；IP→地区 LRU 缓存 |
| 节点心跳桥接 | 上行 Heartbeat → 写 Redis `sandbox:node:<id>`；节点上行队列心跳优先于判题 / 自测结果；单条消息处理失败只记日志不终止流 |
| 节点判活护栏 | 派发与并发统计跳过超过 max(2×心跳间隔, 心跳 TTL) 无上行消息的节点；上行泵退出经 watchdog 触发连接清理 |
| 比赛状态推进 | `contest_transition`：开赛 / 自动封榜（写只读快照）/ 结束（不自动解冻）；封榜前迟到终态在结果 commit 后异步重建快照（30s 去抖） |
| 资源管理 | 不定时清理文件或测试点历史；列表读取 PostgreSQL 目录，引用随业务写入事务更新 |

## 7. S3 对象存储

### 7.1 新装与兼容升级

- 新安装使用 `.env.example` 的 `S3_PROVIDER=rustfs`。Compose 只启动被选中的存储服务，RustFS 使用独立卷 `rustfsdata`，不向宿主机发布端口。应用经内网 `rustfs:9000` 访问。内置服务与应用共用凭证，仅在受信任的私有网络运行。
- **已有部署保留原 `.env`、项目名和卷**。未设置 `S3_PROVIDER` 时 Compose 仍使用 `minio:9000` 和 `miniodata`，忽略旧模板中的宿主 `MINIO_ENDPOINT`。切勿将原卷直接挂载给 RustFS，或用新模板覆盖线上配置。使用 `docker compose --env-file .env -f docker/docker-compose.yml config --services` 核对服务名。避免输出含凭证的完整配置。
- 手动启动后端沿用配置优先级，兼容旧 `[minio]` 和 `MINIO_ENDPOINT/ACCESS_KEY/SECRET_KEY/BUCKET/SECURE`。同一来源的同名项优先 `S3_*`，跨来源仍以进程环境为先。Python 依赖改为 boto3，部署前重新安装依赖或重建后端镜像。
- 外部服务设置 `S3_PROVIDER=external`、`S3_ENDPOINT`、凭证、桶、区域、寻址方式和 HTTPS。Compose 不启动本地存储。应用需要桶探测、列举、读写和删除权限，自动建桶时还需建桶权限。不开放匿名访问。管理页的 TCP 探测仅表示端点可达。

### 7.2 迁移已有桶

**升级应用和迁移数据分开执行**。先保留旧服务并验证应用能访问原桶。备份数据库与对象存储，确认源桶、容量和目标卷。迁移工具面向 PigeonOJ 独占桶的当前对象，不复制历史版本、删除标记、策略、ACL、标签、加密设置和生命周期规则。先确认目标为私有桶并按需单独配置这些策略。单对象使用一次 PutObject，大文件超过服务单次上传限制时需另行处理。

1. 在原 Compose 项目下并行启动独立的 RustFS，例如使用同一个项目名和 `docker/storage-rustfs.yml` 单独启动 `rustfs`，使用独立凭证。核实目标卷就是切换后要用的 `<项目名>_rustfsdata`。不停止源端，不使用 `--remove-orphans` 或 `down -v`。在能访问两端的私网内预建目标桶，后续切换前关闭自动建桶。
2. 从安全的进程环境分别注入 `SOURCE_S3_`、`TARGET_S3_` 前缀的 `URL`（含 http:// 或 https://）、`ACCESS_KEY`、`SECRET_KEY`、`BUCKET`，可选 `REGION`、`ADDRESSING_STYLE`。源凭证只需列举与读取，目标需要列举、读取和写入。不要把凭证写入命令参数、日志或版本库。使用 `--check-db` 时确认应用 `DATABASE_URL` 指向对应数据库。
3. 在 `src/backend` 目录使用仓库虚拟环境。先在线运行前两条，检查桶清单并复制缺失对象。失败可重复运行。排空判题与上传任务，暂停 API、网关、调度器（含 GC）及其他写入者后运行后两条。**任一步失败都不要切换**。

```bash
python -m scripts.migrate_object_storage check
python -m scripts.migrate_object_storage copy
python -m scripts.migrate_object_storage sync
python -m scripts.migrate_object_storage verify --check-db
```

- 默认 4 个并发线程，`--workers` 可设 1–32。清单内存随对象数增长，单对象超过 8 MiB 时缓冲到临时文件。`sync` 会读取两端全部对象，仅写缺失或不同的对象，预留读流量与维护时间。所有命令均不删除对象。目标存在多余对象时需单独核查，`verify` 会失败。
- `verify` 检查 key 集合、逐对象 SHA-256、普通 blob 的 key 摘要、Content-Type、Cache-Control、Content-Disposition、Content-Encoding、Content-Language、Expires 和用户元数据。`--check-db` 使用只读事务核对已完成回填的目录引用，不覆盖历史任意格式 URL。文件 ETag 和修改时间可随服务而变化。
- 校验成功后再更新 `S3_PROVIDER=rustfs`、凭证、桶和区域，移除手动端点覆盖，设置 `S3_AUTO_CREATE_BUCKET=false`，重启各角色。检查旧题评测、SPJ、图片、私信附件、新上传与导题。保留原服务配置和备份至回滚窗口结束。尚无新写入时可恢复旧配置；已有新写入时先停写、备份两端并反向核对增量和删除差异，确认旧桶完整后再回切。

### 7.3 对象布局与回收

SQLite 私有标准产物使用 problems/{pid}/standards/{submission_id}/{case_id} 逻辑键。引用表同时保留生效和暂存引用。标准库缺失或不匹配须重新验题并显式生效。

| 对象 key | 说明 |
| --- | --- |
| `blobs/public/{sha256}` | 公开媒体（用户头像 / 题面插图 / 站点 Logo） |
| `blobs/public/{sha256}@w{width}.webp` | 公开图片缩略图（首次生成，width ∈ 96/192/384/640/960/1280） |
| `blobs/inbox/{sha256}` | 私信附件，仅限鉴权读取。引用来自 `messages.image_keys`，不对管理员开放附件内容。 |
| `blobs/private/{sha256}` | 私有数据（测试点 / SPJ；files 公开接口不可读） |
| `submissions/{submission_id}/cases/{case_id}/output` | 历史遗留只读；新结果不再写入 |

对象按内容哈希寻址并按公开、私有、私信分域。文件字节仍在对象存储，PostgreSQL 的 `storage_objects` 记录元数据，`storage_references` 的每行代表一个资源被一条业务记录引用；同一篇文章内重复引用同一张图只计一次，缩略图继承原图引用。

**升级 0088**：先停掉仍运行旧 GC 的 scheduler/旧版 all 进程，保证同一桶没有旧写入者、旧清理脚本或独立生命周期删除规则。迁移安装事务性触发器，不访问 RustFS，也不改写业务行。设置 `STORAGE_PUBLIC_ORIGINS` 为本安装确实托管文件的公开源 JSON 数组（本部署例：`["https://www.youtro.top"]`），不使用请求 Host 或第三方 CORS 域名代替。切换域名后保留旧别名。随后在 backend 目录：

```sh
python -m scripts.backfill_storage_references --add-configured-origins
```

命令以小批事务回填，支持中断续跑。写路径在同一事务记录引用增删，游标之前新建/编辑的记录不会漏记。补充站点源会重置游标；索引未完成时不能把零条已知引用当成可删除。目录只统计平台持久化、可识别的本地引用，不跟踪外链、用户未保存的草稿、站外热链或浏览访问。每个历史测试点行都是引用来源，不按版本年龄剪枝。旧 `scripts.storage_gc --apply` 已禁用。

资源引用回填后，同一 backend 环境执行 `python -m scripts.reconcile_resources --max-pages 10`，重复直到输出 `complete=True`（每页最多 200 个 S3 元数据项）。后台管理 `POST /api/v1/admin/resources/reconcile` 每次只处理一页，与 CLI 共用持久化游标。并发请求不倒退游标；兜底盘点不下载正文、不创建桶、不因一页缺席判定文件已消失。列表与翻页不触发扫描。若对象被其他 S3 客户端直接移除，已有索引条目可能暂留，人工清理前会重新 HEAD 校验。

仅系统管理员可在「资源管理」逐个确认 `POST /api/v1/admin/resources/cleanup`，提交 `{"object_key":"…","confirm":true}`。不支持批量：仅限内部结构化引用可核验的私信/判题原件；公开媒体、缩略图、未知路径和有变体的原件一律不允许清理。要求历史引用和对象清单都已完成，该文件无引用，且最后上传/去重复用、解绑或首次登记、对象最后修改均已超过 30 天。首次盘点发现的旧文件也从登记时起保护 30 天。

仅允许对经 `GetBucketVersioning` 确认从未启用版本控制的桶执行永久清理；Enabled、Suspended 或无法核验均拒绝。不会删除对象版本历史或更改桶策略。不要在人工清理期间切换版本设置。备份仍按独立保留策略运行。清理会取与引用写入同一把数据库锁，核对对象大小、ETag、修改时间后提交删除意图，再用同一 ETag 条件删除并 HEAD 确认不存在。如果 RustFS 不支持条件删除、网络结果不明或数据库提交失败，返回冲突/服务失败而非报告成功，保留保护状态，不会改用无条件删除。不要通过删数据库行、再次运行旧 GC 或手工清除保护状态来重试。管理员在资源管理中可对该条记录显式确认重试（同一接口提交 retry=true）。仅在原保护条件仍成立且桶明确无版本控制时重新 HEAD；确认同一 ETag、大小和修改时间后条件删除，或者已确认不存在则只完成目录状态。对象变更、权限不足或结果不明时保持保护状态。没有自动重试或解封。目录保留首次删除意图与完成记录的管理员 ID、请求 ID 和时间；请求审计日志的 extra 仅记录资源 key 与是否重试，不记录文件内容。

上传经 `POST /files/upload` 校验后转存 S3，key 由服务端生成（插图解码预算 40MP、2 路并发）。**判题节点不访问 S3**：经网关按 `data_version` 流式拉取（1MB 分块、服务端并发 ≤4）到本地缓存；同题同版本并发拉取合并为一次，缓存大小增量维护、LRU 回收不再全树扫描。测试点不向前端签发预签名 URL。

## 8. 可观测性

- `request_logs`：全量请求（含 `request_id` 追踪），有界队列批量落库（100 条 / 200ms，关闭时 drain）；沙箱执行日志作为子记录归入 `extra`
- `login_logs`：登录 / 登出 / 注册 / 换绑
- `exception_logs`：level（`error` / `warning` / `fatal`）+ traceback + request_id
- 服务器状态每 15s 后台采样，依赖探测限时 2s。分进程由 scheduler 发布 `system:status`（TTL 60s），进程、连接池和容器资源对应 scheduler，请求量为 API 汇总。快照缺失时返回 sampler_ok=false。开发 all 只读进程内快照。

- 请求按秒聚合，耗时仅保留近 5 分钟内最新 10000 条毫秒样本，采样时计算平均值、P95、P99（最近秩法）。数据库连接占用在探测前读取，是瞬时值。Redis 与 S3 并行探测，完成网络探测后再查询数据库。调整连接池前应结合比赛高峰期占用、请求延迟和连接超时记录，保留判题回写余量。
- 实时榜重建只读计分行，缓存中不含昵称或个人行。读取时按用户批量补齐最新昵称，封榜仍走独立快照。

### 个人练习迁移

先应用 `0082_personal_practice`，再部署配套后端和前端。迁移只扩展提交来源约束，不改写旧记录。已有 personal 记录时旧约束无法表示其隐私范围，降级迁移会事务回滚。回退应用时保留新约束及个人记录，避免将个人提交重标为全站或团队来源。

随后应用 `0083_problem_title_snapshots`：为提交和收藏增加可空题名快照，仅在迁移时能证明用户有权读取题名的旧记录中回填当前题名；无法证明权限的历史记录保留 NULL。上线前备份数据库并暂停旧版本写入、等待判题任务完成，预留批量回填时间；迁移完成后同步发布后端、网关、调度器和前端，禁止新旧版本混写。题名或权限变化不再回填旧快照，原提交代码、判题状态及收藏记录保持不变。

## 9. 测试

```bash
# 后端（仓库根目录执行）
.venv/Scripts/python -m pip install -r src/backend/requirements-dev.txt   # 首次或依赖变更后
.venv/Scripts/ruff.exe check src/backend src/judge/node scripts          # 静态检查（ruff.toml）
.venv/Scripts/python src/backend/scripts/check_import_rules.py           # 分层导入规则
.venv/Scripts/python src/backend/scripts/check_i18n_messages.py          # 中文错误消息的英文登记
(cd src/backend && ../../.venv/Scripts/python -m pytest)

# 前端
(cd src/frontend-next && npm run lint:check && npm test && npm run build)

# 判题节点（无需 isolate）
(cd src/judge/node && pytest)

# 判题节点集成（生产镜像不含 pip，测试镜像使用下列命令构建）
docker build --build-arg NODE_REQUIREMENTS=requirements-dev.txt -t judge-test src/judge
docker run --rm --privileged --cgroupns=host -e ISOLATE_INTEGRATION=1 judge-test python3.12 -m pytest -q
# CI 在默认分支推送时运行上述集成测试。普通 PR 运行节点单测及以下配置检查
.venv/Scripts/python docker/check_compose.py
# 或在测试容器内执行
(cd src/judge/node && ISOLATE_INTEGRATION=1 pytest test_isolate_integration.py test_daemon_e2e.py)
```

### 沙箱隔离回归（无需 isolate）

`scripts/verify_sandbox_leak.py` 调用执行器的 staging 计算，确认用户程序经 `/box/data`
只能看到当前测试点的 `stdin`；`scripts/cheat_demo_submit.py` 是它使用的作弊程序样例
（尝试枚举 `.in/.out`），不要手动提交到线上。预期输出末行为 `是否泄露答案: False`：

```bash
.venv/Scripts/python scripts/verify_sandbox_leak.py
```

### 角色约束与授权变更审计（0084）

发布前备份数据库，暂停写入，先升级到 `0084_access_changes`，再同步发布后端和前端。生成列可能重写 user_roles，需预留锁表时间。确认全局角色每人唯一，组织与团队授权对象存在，角色 ID 与 0001、0039 的作用域一致。遇到重复、错域或悬空授权时迁移失败并回滚，由管理员核对修正后重试，不自动选择授权。新增角色需同步更新约束及 ORM。升级后抽查 access_changes 中角色变更前后的记录及请求标识，按平台审计要求规划备份与保留周期。降级前单独导出审计表，降级会删除该表和触发器。

### 社区功能开关迁移（0085）

发布前备份数据库或至少导出 `community.feature_switches` 原值，再应用 `0085_community_switch_keys`。迁移仅规范该配置行的 JSONB 键，无表结构或其他配置改动，不覆盖已有规范键。0084 后端已读取规范键，回退应用时保留迁移后的配置；降级版本号不恢复历史别名，以免功能开关再次失效。上线后检查三个规范键和原开关值，发布配套管理接口以避免旧页面回写旧键。

### 后端测试约定

- `tests/conftest.py` 默认连 `pigeonoj_test` 库（自动 `drop_all` / `create_all`）+ Redis db 15
- 通过进程环境变量 TEST_DATABASE_URL 和 TEST_REDIS_URL 指定独立可清空实例，不接受查询参数。Redis 限 DB 15，业务不得使用 DB 15。每次会话首次使用时重建表，每例重新清空表并播种，结束清空测试 Redis。不要并行共享测试库。
- pytest async 测试共享会话级事件循环与数据库连接池，会话结束删除测试表并释放连接池
- Alembic 真实迁移回归由 CI 独立运行，不使用 ORM 建表。本地在专用测试 PostgreSQL 实例（测试账号需有 CREATE DATABASE 权限）上设置 TEST_DATABASE_URL 及 RUN_MIGRATION_TESTS=1，执行 `.venv/Scripts/python -m pytest src/backend/tests/test_personal_practice_migration.py src/backend/tests/test_community_switch_migration.py -q`。测试创建随机命名的独立 `*_test` 数据库，逐级迁移至旧版、播种历史记录后升级并验证约束，结束自动删除该库；不读取或改写常规测试库的业务表，不连接 Redis。
- 业务测试默认 FakeStorage；真实对象存储冒烟默认跳过，启动本地 RustFS 或旧服务，配置测试端点和凭证后使用独立的 `-smoke` 后缀桶执行：
  `STORAGE_SMOKE=1 S3_BUCKET=pigeonoj-smoke .venv/Scripts/python -m pytest src/backend/tests/test_storage_smoke.py`

### 判题节点测试覆盖

- 单元（无需 isolate）：SPJ 判定映射、指标采集、执行器 argv 与 meta 状态映射、box 池借还重建、管理页解析与配置写回
- 集成（真机 isolate）：三语言 AC/WA/CE/TLE/MLE/OLE/RE、SPJ 四种结局、沙箱边界（作业目录只读、`/tmp` 可写、box 不跨运行泄漏、无网络）、并发 box 隔离、连跑 60 次无泄漏；`test_daemon_e2e.py` 覆盖注册 → 派发 → 拉取数据 → 判题 → 回传全链路

### 测试策略

- 单元测试覆盖 Service；集成测试覆盖 Route → Service → Repository
- 端点覆盖：成功 + 每种错误码 + 边界值
- 判题 / 沙箱相关测试无沙箱环境时 skip 或 mock

### 前端工程化

- 格式化由 Prettier 负责，ESLint 关闭格式类规则
- Vitest jsdom 环境（dict.ts / http.ts 依赖 localStorage 与 DOMPurify）；测试与被测文件同目录，命名 `*.spec.ts`
- 模板内联事件禁止多条语句（Prettier 折行后生成非法表达式）

### 开发辅助脚本（`src/backend/scripts/`）

在 `src/backend` 下用根目录 `.venv` 解释器执行：

```bash
python -m scripts.bootstrap_admin         # 管理员引导
python -m scripts.bootstrap_demo_users    # 演示账号引导
python -m scripts.smoke_test              # 端到端冒烟
python scripts/verify_db.py               # 校验迁移与种子数据
python scripts/check_import_rules.py      # 分层导入规则机械检查
python scripts/check_i18n_messages.py     # 中文错误消息的英文登记检查
python -m scripts.import_fps_problems <xml|zip|kpp|URL> ... # 题目包导入（FPS/Polygon/Kattis-ICPC，--format 可选）
python -m scripts.import_fps_problems --format polygon --dry-run <polygon.zip>
python -m scripts.import_fps_problems --format icpc --language en <kattis.zip>
python -m scripts.import_fps_problems --format loj <loj-fps.zip>   # LibreOJ FPS 专用解析
python -m scripts.crawl_loj --begin 100 --end 199         # LibreOJ 题目爬取
```

> 详细用法见 `src/backend/scripts/README_import_fps_problems.md`、`docs/problem-formats.md` 与 `README_crawl_loj.md`。
> 判题镜像内置 `src/judge/node/testlib.h`（Polygon checker 常用头文件），SPJ 编译命令带 `-I/opt/judge-node`。

### 9.1 作业与比赛阶段迁移

0076 将 `homeworks.set_id` 改为可空，保留已有作业及来源。部署时先备份并执行 `alembic upgrade head`，同步发布前端和 API。新作业使用自主组题或组织题单，旧版创建参数已停用。存在自主组题或组织来源的作业时拒绝降级到 0075。

0073 新增虚拟比赛参与者表，将已有场次创建者回填为首位参与者，并保留原时间和提交。部署时暂停旧版本写入，备份后执行 `alembic upgrade head` 并同步发布 API 和前端。已出现多位参与者或未来预约时，迁移会拒绝降级到 0072，以免丢失参与者或提前开放比赛。未增加周期任务。

0072 新增虚拟参赛表和提交关联，部署前备份并执行 `alembic upgrade head`，同步更新 API、网关和前端。已有虚拟参赛记录时降级会被拒绝，需恢复升级前备份并单独保留新增记录。

升级至 0071 前备份数据库，暂停旧版服务写入并等待判题任务完成。按部署流程执行 `alembic upgrade head`，同步更新 API、网关、后台调度器和前端。迁移对比赛提交按原 is_after_contest 转成 post 或 official，其他提交的 contest_phase 为 NULL，随后删除旧列。迁移会更新历史比赛行并建索引，大库请预留维护时间。已有作业或赛前测试时禁止直接降级，需恢复升级前备份并单独处理新增数据。

### 9.2 清理历史私信举报

升级至 0072 会删除所有私信举报及其处理结果通知和对应收件记录。不会删除或更改私信、附件、会话、其他类型举报或通知；历史已移除的私信仍保持原状。先备份数据库并暂停旧版后端写入，再运行 `alembic upgrade head`，前后端更新完成后恢复服务。降级只撤销禁止写入私信举报的数据库约束，已删记录不会恢复；需要恢复历史记录时请用升级前备份。

### 9.3 团队加入申请通知与独立迁移分支

`0091_team_application_notices` 从 `0089_user_code_drafts` 独立升级：新增申请事件类型，同一来源申请可分别保存一次申请提醒和一次审批结果，收件人及已读记录保持独立。原待审申请只计入数量，不回填通知。降级时把已有申请提醒转换为普通系统通知并清除申请及团队关联，以保留收件记录及已读时间，而不是删除该事件。

`0090_deletion_guards` 是从 0089 分出的另一迁移分支，`0092_merge_team_notices_deletion` 合并两者且无额外数据库操作。完整版本使用 `alembic upgrade head`，发布前备份并核实当前 revision、目标迁移链和后端版本；如果单独发布一条分支，仅升级到已确认包含于该版本的具体 revision，不能盲目升级到 main 的合并 head。迁移和应用版本需配套；降级或切换分支需独立验证数据兼容性。

## 10. 生产检查清单

- [ ] 环境变量已配置且无默认弱值
- [ ] `JUDGE_GATEWAY_TOKENS` 已设置
- [ ] `CORS_ORIGINS` 已设为实际域名
- [ ] 数据库迁移已执行
- [ ] 初始管理员已创建（勿用演示账号当生产管理员）
- [ ] HTTPS 已启用，HTTP 仅 301 跳转 HTTPS（`/.well-known/` ACME 校验除外）
- [ ] `.env` 未提交版本控制
- [ ] S3 私有桶已创建，后端具备读写、列举和删除权限，旧部署已核对源卷和端点
- [ ] 沙箱节点已注册且健康
- [ ] SMTP 已配置（否则生产环境验证码发信返回 5001）

## 11. 禁止事项

- 不硬编码 URL、端口、密钥
- 不在 Dockerfile 中写死环境变量值
- 不把 `.env` 打包进镜像
- 生产环境不暴露 `debug` 级别日志
- 测试点对象不向前端暴露预签名 URL
- 不用全局 Python 跑后端命令（必须用根目录 `.venv`）
