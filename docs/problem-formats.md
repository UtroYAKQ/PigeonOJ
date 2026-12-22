# 题目包交换格式（FPS / Polygon / Kattis-ICPC）

本文件是题目导入 / 导出的格式契约总览，与 `docs/contracts.md` §7.8 配合阅读。
FPS 的字段细节仍以 `docs/fps-format.md` 为准。

## 1. 支持范围

浏览器内数字编号测试点 ZIP 导入独立于题目包。仅 SQLite 时要求每点一个可为空的 .in，允许省略同名 .out。空 .out 表示查询返回零行。SQLite 的 .out 直接使用 UTF-8 的 Linux sqlite3 非交互 `-header -list` 输出，有结果时首行是列名、列用竖线、行用 LF（含最后一个 LF）；判题按原始字节比对。ZIP 导入保留 BOM、行尾等内容不做转换。已有无表头、Tab 格式或依赖自动补行尾的 .out 需要出题人自行换成新格式，再验题并生效。普通题仍要求配对。题目包导入默认使用常规语言，现有交换格式无法表示 SQLite 标准库，含生效标准库的题目拒绝导出。

| 格式 | 识别标记 | 导入 | 导出 |
| --- | --- | --- | --- |
| FPS（本 OJ 标准） | XML 根元素 `<fps>` / `.fps` / `.xml` | 支持 | 单题 XML；批量 ZIP 内含 `fps.xml` |
| LOJ FPS（LibreOJ） | `<fps>` 且题面含 `ui top attached block header` / `font-content` | 专用解析（拆章节、抽样例） | 不支持（仅导入） |
| Polygon standard package | ZIP 根目录或一层目录内 `problem.xml` | 支持（pass-fail） | 单题 / 批量 ZIP，目录内 `problem.xml` |
| Kattis / ICPC problem package | ZIP 根目录或一层目录内 `problem.yaml` | 支持 `legacy` / `legacy-icpc` / `2025-09` | `2025-09`（默认）或 `legacy-icpc` |

`POST /api/v1/admin/problems/import?format=auto|fps|loj|polygon|icpc` 默认 `auto`：
按 `problem.xml` → `problem.yaml` → `<fps>` 的顺序识别；`<fps>` 内容带 LibreOJ 标记时自动落入 `loj`。单次上传上限 256MB，
解压总量上限 256MB，文件数上限 10000。可另传 `visibility=public|private`（默认 `public`），统一设置此次导入的新题可见性。

## 2. 通用入库语义

- 有测试点 → `published`（含带可重建 checker 的题；回填 `verified_at` / `published_at`，与 FPS 种子语义一致）
- 无测试点 → `draft`
- 有可重建 checker → 随题写生效 SPJ（`spj_oss_id`），不再走暂存 / 验题晋升；仅标记无源码 → 跳过
- 同标题且题面 sha256 相同 → `duplicate`；同标题不同题面正常导入
- 包格式识别成功但含平台不支持能力 → `unsupported`（逐题不阻断其他题）
- 测试点内容落 MinIO（原样字节，不经过 UTF-8 转换）；展示样例存 `problems.samples`
- 包内图片会重新上传到导入人的 `users/{owner}/images/` 空间并改写题面引用
- 导入人即 owner；API 导入使用所选可见性，包括仍为草稿的题；CLI 默认 `public`。不会更改已有重复题的可见性。

## 2.1 LibreOJ FPS（`loj`）

LibreOJ FPS 与标准 FPS 共用 `<item>` / `test_input` / `test_output` 骨架，但：

- `input` / `output` / `sample_input` / `sample_output` 为空；
- 全部题面在 `description` 的 HTML 里；
- 样例嵌在 `样例输入N` / `样例输出N` 的 `<pre><code>` 中。

`format=loj`（或 auto 识别）会：

1. 把 `description` 外层 `ui bottom attached segment font-content` 内容作为题面描述；
2. 按 `h4.ui.top.attached.block.header` 拆出输入格式 / 输出格式 / 数据范围与提示；
3. 从样例区抽取 `samples[]`；
4. 旧版 KaTeX HTML 由前端 `upgradeLegacyKatex()` 抽取 LaTeX 源并用当前 KaTeX 重新渲染；抽取失败时回退到兼容 CSS + DOMPurify 安全 inline-style 过滤；
5. 设置汇总 `format=loj`。

## 3. Polygon standard package

### 3.1 目录示例

```text
{package}/
  problem.xml
  statements/english/problem-properties.json
  statements/english/problem.html
  statements/english/problem.tex
  statements/english/example.1
  statements/english/example.1.a
  tests/1
  tests/1.a
  checker/checker.cpp
  solutions/main.cpp
```

### 3.2 字段映射

| Polygon | PigeonOJ |
| --- | --- |
| `names/name[@language]@value` | `problems.title`（优先 English / 配置语言） |
| `judging/testset[@name='tests']/time-limit`（毫秒） | `time_limit_ms` |
| 同上 `memory-limit`（**字节**） | `memory_limit_mb = bytes // 1 MiB` |
| `statements/<lang>/problem-properties.json` 的 `legend` / `input` / `output` | `description` / `input_description` / `output_description` |
| `problem-properties.json` 的 `notes` | `problems.samples[].explanation`（`%BEGIN/%END` 分块）及 `note` |
| `problem-properties.json` 的 `tutorial` | `problems.solution`（Markdown 题解文本） |
| `problem-properties.json` 的 `sampleTests` | `problems.samples` |
| `tests/test[*]` + `input-path-pattern` / `answer-path-pattern` | 判题测试点（原样字节） |
| `tests/test[@sample='true']` | 若 JSON 未提供样例，则作为展示样例 |
| `assets/checker[source]`（C++ testlib） | 生效 SPJ（`spj_oss_id`；有测试点即 `published`） |
| `assets/interactor` | `unsupported`（平台暂不支持交互题） |
| `assets/solutions/solution[@tag='main'/'correct'/'ok']` | `problems.solution` 标程代码块 |
| `tags/tag[@value]` 或 `problem-properties.json.tags` | 题目标签（≤8） |

- 只导出生效集内容；Polygon `pretests` 不导入。
- `memory-limit` 单位为字节（不是 MB），这是导入最常见错误，必须按字节换算。
- Polygon checker 若 `#include "testlib.h"`，判题镜像需提供该头文件；PigeonOJ 的 SPJ
  调用协议与 testlib 一致（`input output answer`，退出码 0/1/2/3/4）。
- 题面中的 HTML 表格 / 列表 / 图片保留为经过白名单净化的 HTML；Frontend 以
  Markdown + sanitized HTML 子集渲染。

## 4. Kattis / ICPC problem package

### 4.1 目录示例

```text
{package}/
  problem.yaml
  statement/problem.en.md                 # 2025-09（也兼容 problem_statement/）
  problem_statement/problem.en.tex        # legacy / legacy-icpc
  data/sample/01.in
  data/sample/01.ans
  data/secret/01.in
  data/secret/01.ans
  submissions/accepted/main.cpp
  input_validators/validator.py
  output_validators/...                   # 暂不支持
```

### 4.2 字段映射

| Kattis / ICPC | PigeonOJ |
| --- | --- |
| `problem.yaml.name`（字符串或语言 map，优先 `en`） | `problems.title` |
| `limits.time_limit`（秒，2025-09） | `time_limit_ms`；legacy 未提供时默认 1000ms 并警告 |
| `limits.memory`（MiB） | `memory_limit_mb` |
| `source` / `source.name` | `problems.background` |
| `keywords` | 题目标签（≤8） |
| `statement/problem.<lang>.md` / `problem_statement/problem.<lang>.tex` | 题面三段（description / input / output / note） |
| `data/sample/*.in|.ans` | `problems.samples`，默认同时加入判题测试点 |
| `data/secret/**/*.in|.ans` | 判题测试点（递归展平、按路径字典序） |
| `submissions/accepted/*` | `problems.solution`（首个可识别代码文件） |
| `output_validators/`、`validation: custom` | `unsupported`（v1） |
| `type: scoring|interactive|multi-pass|file-output|submit-answer` | `unsupported` |
| `attachments/`、`input_validators/` | 忽略并记录 warning（不执行包内代码） |
| `testdata.yaml` 分组 / 评分 | 忽略分组，扁平导入并记录 warning |

## 5. 导出

### 5.1 Polygon

单题 `GET /api/v1/admin/problems/{id}/export?format=polygon` 返回 ZIP：

```text
{slug}/problem.xml
{slug}/statements/english/problem.{html,tex,properties.json}
{slug}/statements/english/example.N
{slug}/tests/N / N.a
{slug}/checker/checker.cpp                 # 有 SPJ 时
{slug}/solutions/main.cpp                  # solution 中有代码块时
```

`problem.xml` 的 `memory-limit` 以字节写出；测试点编号从 1 开始，样例通过
`problem-properties.json.sampleTests` 引用 `example.N`。

### 5.2 Kattis / ICPC

单题 `GET /api/v1/admin/problems/{id}/export?format=icpc&version=2025-09|legacy-icpc`
返回 ZIP：

```text
{slug}/problem.yaml
{slug}/statement/problem.en.md             # 2025-09
{slug}/problem_statement/problem.en.tex    # legacy-icpc
{slug}/data/sample/NN.in / NN.ans
{slug}/data/secret/NN.in / NN.ans
{slug}/submissions/accepted/main.<ext>
{slug}/input_validators/validator.py       # 结构占位，真实校验需替换
```

`problems.solution` 中存在可识别的 fenced code block 时导出 `submissions/accepted`；缺失时导出迁移用不完整包并附 `WARNING.txt`。
`input_validators/validator.py` 是保证包结构完整的占位校验器（exit 42），不代表真实输入校验。
`output_validators` / 交互题当前不导出。

## 6. 安全规范

- ZIP 路径必须为相对路径；拒绝绝对路径、`..`、符号链接、重复文件。
- XML 拒绝 `<!DOCTYPE` / `<!ENTITY`；YAML 拒绝自定义标签；所有 manifest 限制 8MB。
- 单测试文件 ≤8MB，单题面资产 ≤5MB，单题解 / SPJ ≤256KB，样例 ≤10 组（单侧 ≤64KB）。
- 导入阶段不执行包内 `build` / `run` / 输入校验器 / 输出校验器；SPJ 只落库，由判题节点
  在 isolate 内编译执行。
- 题面 HTML 采用与前端一致的允许列表净化；前端再次 DOMPurify 过滤。
