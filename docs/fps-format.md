# FPS 题库交换格式协议

> freeproblemset（HUSTOJ 题库交换格式）在 PigeonOJ 的导入 / 导出契约。
> 改 `app/services/problem/importer.py` 或处理跨站题库迁移前先读本文件。

## 1. 定位

FPS 是 XML 形式的题库交换格式。PigeonOJ 只把它作为**导入 / 导出中介**，不把 XML 落库：

- 导入：`POST /admin/problems/import`（admin，ZIP / XML）与 CLI `python -m scripts.import_fps_problems` 共用 `importer.py` 核心。
- 导出：`GET /admin/problems/{id}/export`（单题 XML）、`GET /admin/problems/export?ids=...`（批量 ZIP）。

导入 / 导出双向字段映射互为逆运算；除标注为 PigeonOJ 扩展的字段外，均按 freeproblemset 常见形态兼容。

## 2. 文档结构

```xml
<fps>
  <item>...</item>
  <item>...</item>
</fps>
```

- 根元素必须是 `<fps>`，否则解析失败（API 返回 `1001`）。
- 只读取根下**直接子元素** `<item>`。
- 每个 `<item>` 对应一道题；同一文件可含多道题。
- 未知元素忽略，不报错。

## 3. 字段规范

### 3.1 字段总表

| 元素 | 属性 | 导入落库 | 导出来源 | 说明 |
| --- | --- | --- | --- | --- |
| `<title>` | — | `problems.title` | `problems.title` | 缺省「未命名题目」，截断 255 |
| `<time_limit>` | `unit` | `problems.time_limit_ms` | 同左，`unit="ms"` | 默认单位 `s`；`s`/`sec` 换算毫秒；1 ~ 3600000 |
| `<memory_limit>` | `unit` | `problems.memory_limit_mb` | 同左，`unit="mb"` | 默认单位 `mb`；`kb`/`k`、`gb` 换算；1 ~ 4096 |
| `<description>` | — | `problems.description` | 同左 | 缺省回退标题 |
| `<input>` | — | `problems.input_description` | 同左 | 缺省「无」 |
| `<output>` | — | `problems.output_description` | 同左 | 缺省「无」 |
| `<hint>` | — | `problems.note` | `problem.note` | 题面说明 |
| `<source>` | — | `problems.background` | `problem.background` | 题目来源 / 背景 |
| `<sample_input>` | `name?` | `problems.samples[].input` | 同左 | 与 `<sample_output>` 按顺序配对 |
| `<sample_output>` | `name?` | `problems.samples[].output` | 同左 | 展示样例，不参与判题 |
| `<test_input>` | `name?` | 测试点输入（MinIO） | 生效测试点输入 | 每对生成一条 `test_cases` |
| `<test_output>` | `name?` | 测试点期望输出（MinIO） | 生效测试点期望输出 | 与 `<test_input>` 按顺序配对 |
| `<solution>` | `language?` | `problems.solution`（官方题解 Markdown） | `problem.solution` | 可多个，拼成代码块 |
| `<spj>` | — | 暂存特判程序（MinIO） | 生效特判程序源码 | 文本为 C++17 checker 源码 |
| `<difficulty>` | — | `problems.difficulty` | 同左 | 非负整数（CF 难度分）；无效 / 负值 → 未评分 |
| `<tag>` | — | `problem_tags` 关联 | 题目标签 | **PigeonOJ 扩展**，见 §4 |
| `<tags>` | — | 同上 | 不生成 | **PigeonOJ 扩展**容器，见 §4 |

### 3.2 数值解析

- `time_limit` / `memory_limit`：文本按浮点解析，失败按 `0` 处理，再夹到合法区间。
- `unit` 大小写不敏感；缺省时 `time_limit` 用 `s`、`memory_limit` 用 `mb`。
- `<difficulty>`：`int(float(text))`；负数视为未评分（`NULL`）。

### 3.3 成对元素

- `sample_input` / `sample_output`：按文档顺序左右配对；两侧数量不一致时按较少一侧截断并记日志。
- `test_input` / `test_output`：同上。
- 双方 `name` 均存在且不一致时记警告，仍按顺序配对。
- 两侧均为空、或任一侧超过大小上限时跳过该组。

### 3.4 `<solution>` 标程

每个 `<solution>` 读取 `language`（缺省 `text`）与代码文本，导入时拼成：

````markdown
标程（python3.12）

```python3.12
print("hello")
```
````

多个标程以空行分隔。拼装结果超过 256KB 时整段丢弃（不写官方题解）。

导出时官方题解原样写入单个 `<solution language="markdown">`。

## 4. 标签扩展协议（PigeonOJ）

标准 FPS 没有标签字段。PigeonOJ 增加以下扩展，导入 / 导出双向支持。

### 4.1 形态

同一种标签可用两种写法，可混用：

```xml
<item>
  <tag>图论</tag>
  <tag>动态规划</tag>
  <tags>
    <tag>入门</tag>
  </tags>
</item>
```

- 直接子元素 `<tag>` 与 `<tags>` 下的 `<tag>` 都会被读取。
- 读取顺序：先全部直接 `<tag>`，再 `<tags>/<tag>`。

### 4.2 规范化

导入时对每个标签名执行：

1. 去首尾空白；
2. 空串剔除；
3. 单名截断到 64 字符（对应 `problem_tags.name` 上限）；
4. 去重并保持首次出现顺序；
5. 最多保留前 8 个（对应打标契约上限）。

### 4.3 导入关联语义

逐题建库时，对规范化后的每个标签名：

| 现状 | 行为 |
| --- | --- |
| 标签已存在且启用 | 直接关联，复用其颜色 |
| 标签不存在 | 按名新建，状态 `active`，颜色为空 |
| 标签同名但已归档 | 恢复为 `active`，更新时间，再关联 |

说明：

- 这是**导入专用**语义。手工打标接口（`PUT /problems/{id}`）仍遵循「标签必须预先由 admin 创建、未知 / 归档返回 `1001`」的契约，二者不可混用。
- 标签关联与题目入库在同一数据库事务；单题失败整体回滚，不残留半套标签。
- 同一导入批次内，后一题可复用前一题刚创建的同名标签。

### 4.4 导出语义

- 题目的全部关联标签写为扁平 `<tag>标签名</tag>`（不生成 `<tags>` 容器）。
- 按标签名排序输出。
- 无标签的题目不输出 `<tag>`。

### 4.5 缺失与兼容

- 标准 FPS 不含标签字段时，导入结果就是无标签题目，不报错。
- 标签名超过 64 字符会被截断后入库；截断后重名会被去重。
- 超过 8 个的标签仅前 8 个生效，其余忽略。

## 5. 导入语义

### 5.1 单题状态判定

| 条件 | 导入结果状态 |
| --- | --- |
| 有测试点且无 `<spj>` | `published`（回填 `verified_at` / `published_at`） |
| 无测试点且无 `<spj>` | `draft` |
| `<spj>` 带 checker 源码（staged 模式） | `draft_spj`（恒草稿，源码写暂存集） |
| `<spj>` 仅标记、无源码 | `skipped_spj`（无法重建 checker） |
| 标题与库内已有题目重复 | `duplicate`（跳过） |
| 解析或入库异常 | `failed`（单题失败不阻断后续题目） |

补充：

- 导入人即题目 `owner`，可见性固定 `public`。
- 无测试点的题无法判题，须人工补点并走验题 / 发布流程。
- SPJ staged 模式把 checker 写入暂存集，验题通过后 apply 晋升为生效集。

### 5.2 样例与测试点

- 展示样例写入 `problems.samples`（`input` / `output`），最多 10 组，单侧 ≤64KB。
- 测试点内容由后端生成对象 key 上传 MinIO，逐条写 `test_cases` 行，并回填 `active_case_ids`。
- 测试点单侧 ≤8MB；无显式条数上限。

### 5.3 图床转换

题面字段（`description` / `input` / `output` / `hint` / `source`）中的 Markdown 内嵌图：

```
![alt](data:image/png;base64,...)
```

- 仅识别 Markdown 形态；HTML `<img>` 原样保留，不转换。
- 格式白名单：JPG / JPEG / PNG / WEBP / GIF。
- 单张 ≤5MB、单题累计 ≤20MB；超限、格式不支持、解码失败替换为占位文本。
- 图片写入导入人 `users/{owner_id}/images/` 空间，题面替换为站内 URL。
- 导出时站内插图拉回对象存储并转回 base64（自包含、可跨站迁移）；对象缺失或非图片时保留原样引用。

## 6. 导出语义

- **只导出生效集**：`active_case_ids` 对应测试点、生效 SPJ（`spj_oss_id`）、`samples`；暂存集（`pending_*`）不导出。
- 字段反向映射：`note` → `<hint>`、`background` → `<source>`、`difficulty` → `<difficulty>`、题目标签 → `<tag>`。
- 可选字段为空时不输出对应元素（如 `note`、`background` 为「无」、`solution` 为空、`input` / `output` 为空）。
- 单次最多导出 20 题，原始内容总量 ≤256MB。
- 单题导出返回 XML 附件；批量导出返回 ZIP（内含单文件 `fps.xml`），可直接回灌导入端点。
- 附件下载为原始响应，不经 `{ code, message, data }` 信封。

## 7. 限制与安全护栏

| 项 | 上限 |
| --- | --- |
| 上传压缩包 | 64MB |
| 单个 XML | 64MB |
| ZIP 累计解压 | 256MB |
| 单次导入题目数 | 不设上限（受包体积 / 解压上限约束） |
| 展示样例 | 10 组，单侧 64KB |
| 测试点单侧 | 8MB |
| 官方题解（拼装后） | 256KB |
| SPJ checker 源码 | 256KB |
| 单张内嵌图 | 5MB |
| 单题内嵌图累计 | 20MB |
| 每 item 标签 | 8 个，单名 64 字符 |
| 单次导出 | 20 题、总量 256MB |

安全处理：

- ZIP 逐条读取、先按声明大小再按实际解压字节校验，防解压炸弹。
- ZIP 文件名兼容 cp437 → GBK；只收集 `.xml` / `.fps`。
- XML 先做常见 HTML 实体归一（DTD 之外的 `&nbsp;` 等）；UTF-8 解码失败回退 GBK。
- 对象存储 key 由服务端生成，不信任 XML 内路径。

## 8. 完整示例

```xml
<?xml version="1.0" encoding="UTF-8"?>
<fps>
  <item>
    <title>A+B Problem</title>
    <time_limit unit="s">1</time_limit>
    <memory_limit unit="mb">256</memory_limit>
    <description><![CDATA[求两个整数之和。]]></description>
    <input><![CDATA[一行两个整数 a, b。]]></input>
    <output><![CDATA[输出 a + b。]]></output>
    <hint><![CDATA[注意数据范围。]]></hint>
    <source><![CDATA[入门题库]]></source>

    <sample_input><![CDATA[1 2]]></sample_input>
    <sample_output><![CDATA[3]]></sample_output>

    <test_input name="case1"><![CDATA[1 2]]></test_input>
    <test_output name="case1"><![CDATA[3]]></test_output>

    <solution language="cpp17"><![CDATA[
#include <iostream>
int main() { int a, b; std::cin >> a >> b; std::cout << a + b; }
]]></solution>

    <difficulty>800</difficulty>

    <tag>数学</tag>
    <tag>入门</tag>
    <tags>
      <tag>模拟</tag>
    </tags>
  </item>
</fps>
```

导入结果：

- 题目已发布（有测试点且无 SPJ）；
- 三个标签「数学」「入门」「模拟」自动关联，不存在则新建；
- 官方题解为 `cpp17` 代码块；
- 难度 800。

导出同一题时输出扁平 `<tag>`、生效测试点、样例与 `solution language="markdown"`，可再次导入且不丢标签。

## 9. 失败与错误

- XML 非 `<fps>`、ZIP 内无 XML、压缩包为空等格式错误：API `1001`，CLI 打印错误。
- 单题入库失败：计入 `failed`，不阻断同批其余题目。
- 单题失败时回滚该题事务，并尽力清理已上传的 MinIO 对象。
- 同标题题目跳过（幂等），重复导入不产生新题。