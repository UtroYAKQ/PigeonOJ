# 题目包导入（`import_fps_problems.py`）

支持 FPS / Polygon / Kattis-ICPC 题目包导入，**直写 DB + MinIO**，不走 API 验题流程。
解析 / 入库核心在 `app/services/problem/`，与 `POST /admin/problems/import`
管理端点（题目管理页「导入」按钮）共用同一实现。格式总览见 `docs/problem-formats.md`。

```bash
cd src/backend
python -m scripts.import_fps_problems --dry-run <fps.xml | fps.zip | polygon.zip | icpc.zip | URL> ...
python -m scripts.import_fps_problems --format loj <loj.zip> ...   # LibreOJ FPS
python -m scripts.import_fps_problems --format polygon <polygon.zip> ...
python -m scripts.import_fps_problems --format icpc --language en <kattis.zip> ...
python -m scripts.import_fps_problems --format auto --include-samples --limit 50 <数据源> ...
```

## 数据源

- 本地 `.xml` / `.fps` / `.zip` / `.kpp` / **目录**（递归收集）或 URL
- `github.com/blob/...` 链接自动转 raw，raw 不可达时回退 api.github.com（返回 HTML 页面会被嗅探跳过）
- TK 题库（tk.hustoj.com，HUSTOJ FPS 包）下载的 zip 可直接整目录导入

## 格式与参数

| 参数 | 说明 |
| --- | --- |
| `--format auto\|fps\|loj\|polygon\|icpc` | 默认 `auto`：按 `problem.xml` → `problem.yaml` → `<fps>` 自动识别；`fps` 为本 OJ 标准，`loj` 为 LibreOJ 专用解析 |
| `--language` | 题面语言，默认 `en`；Polygon 对应 `statements/<lang>` |
| `--testset` | Polygon testset 名称，默认自动优先 `tests` |
| `--include-samples` | 将样例同时作为判题测试点导入（默认只作展示样例） |
| `--include-spj` | 导入带 checker 的题；源码写暂存集并保持草稿 |
| `--owner-email` | 归属用户；缺省取首个全局 admin |
| `--limit N` | 本次最多导入 N 题 |
| `--dry-run` | 只解析打印，不写库 |

## 行为规则

- 题面 / 说明按原文存 Markdown + sanitized HTML 子集；标程以代码块形式存入官方题解；
  `hint` → 题面说明，`source` → 题目背景
- **有测试点 → published**（无 SPJ 时回填 `verified_at`）；**无测试点 → draft**
- 带 SPJ：默认跳过；`--include-spj` 时 checker 源码写**暂存集**并导入为 `draft_spj`
  （验题通过后 apply 晋升；仅标记无源码的题仍跳过）
- Kattis `scoring` / `interactive` / custom output validator 与 Polygon interactive
  标记为 `unsupported`；测试分组拍平
- 同标题且题面相同时跳过（幂等，可重跑）；同标题但题面不同则导入；标签自动创建 / 恢复；每 item ≤8 个
- 需本地 PG / MinIO 已启动且迁移已执行；MinIO 不可用时导入会在预检阶段返回 1001（带测试点的题无法落测试数据）；ZIP ≤64MB、解压累计 ≤256MB、
  单测试点 >8MB / 样例 >64KB 按契约上限丢弃
- 包内 `build` / `run` / 输入校验器 / 输出校验器不执行；ZIP 路径穿越 / 符号链接 /
  DTD / 自定义 YAML 标签拒绝