# 前端设计规范

> 设计系统、布局、组件、i18n 与质量门禁。改 `src/frontend-next/` 前必读。
> 正式赛、虚拟场次和作业的提交展示统一使用必填的 `submissions_scope`。仅 `own` 和 `all` 开放相应记录，字段缺失或未知时关闭。禁止通过角色、比赛状态或本地时间推断提交范围。
>
> API / 权限 / 数据模型见 `contracts.md` 与 `architecture.md` §5。
> `src/frontend/` 为旧版（naive-ui）实现，仅作迁移参考；行为、路由与 API 契约以本文件与新工程为准。

## 1. 技术栈

Vue 3 · Vue Router 4 · Pinia · **shadcn-vue**（reka-ui 无头组件）· Tailwind CSS v4 · vue-i18n · CodeMirror 6（按语言异步加载语法包，切换语言时忽略过期结果，加载失败保留纯文本编辑）· highlight.js（展示侧同步高亮）· vue-sonner（Toast）· lucide 图标（`@lucide/vue`）。

未经决策记录不得替换或新增同类框架。shadcn-vue 通过 `components.json`（style `new-york`）管理，`components/ui/` 原子组件统一从 `@/lib/utils` 引入 `cn`；新增组件用 `npx shadcn-vue add <name>` 增量添加。

## 2. 设计系统

### 2.1 外观基调

- 中性 shadcn 基调：浅色 `#ffffff / #0d0d0d`，深色 `#212121 / #ececec`；1px `--border` 描边
- **卡片统一 `rounded-md border bg-card`、无阴影**；浮层（Dialog / Popover / Dropdown）保留 shadcn 默认阴影以示层级
- 全站单选下拉（含题目筛选、编辑、提交记录及分页）统一使用公共 `SelectContent` 的 `popper` 定位，沿触发器起始边对齐，优先向下展开，空间不足时自动避让。沿用组件自带的 4px 间距，不重复添加偏移。题目标签多选使用同样对齐方式的可搜索 Popover。
- 列表表头统一 `bg-surface`（`--surface` 令牌，与 Markdown 表头同一表面层），高度统一 40px
- 外观以 shadcn 默认为准，不逐组件自定义变体；深色下的可见性问题优先通过令牌解决

### 2.2 色板与令牌

- `--surface`（浅 `#f7f7f8` / 深 `#2f2f2f`）用于内嵌表面：Markdown 表头、列表表头、次级面板、占位块；深色下与卡片同色，避免表头出现比容器更黑的条带
- 品牌橙 `--brand`（浅 `#d9480f` / 深 `#f08a5d`）**只用于强调**：链接 hover、选中态点缀、Markdown 链接；主按钮为近黑中性色；Logo 保持透明底原色显示
- 语义色 success / warning / info / destructive 经 `components/common/tone.ts` 统一映射，由 `StatusTag`、`ToneBadge` 消费；**禁止页面各自硬编码**
- 令牌唯一来源：`src/assets/main.css` 的 `:root` 与 `.dark`。组件只允许引用 token，禁止硬编码色值
- 字体：Geist + Noto Sans SC（正文 / 标题）、Geist Mono + JetBrains Mono（代码）；字号 13–15px 为主，表格与工具条 12–13.5px
- 圆角统一取最小档：`main.css` 的 `--radius-*`（xs ~ 4xl）全部为 4px，卡片 / 按钮 / 输入框 / 弹窗 / 标签一律 4px 小圆角，保持克制一致；除头像 / 徽标等 pill 外不要写死 `rounded-full` 或任意圆角值
- 暗色模式：`html.dark` class 驱动（Tailwind `dark:` 变体 + CodeMirror `--code-*` 主题变量同步）；首屏由 `index.html` 内联脚本读 localStorage 提前置 class 避免闪烁；登录后跟随用户偏好
- 深色控件可见性：`--border` 0.16 / `--input` 0.24 / `--accent` #3a3a3a，保证分页下拉边框与 hover 底色可辨（不改组件变体）

### 2.3 应用壳

1. **侧栏**：展开 256px / 收起 0；`bg-sidebar` 浅灰面，品牌块（站点 Logo 或 Bird 图标，透底无底色块）+ 站点名 + 副标题；导航项 36px 高、圆角 6px，选中项白底 + 边框；前台导航为 首页 / 题库 / 题单 / 比赛 / 团队 / 广场；组织入口只在账户菜单（`/orgs/mine`），不进侧栏与命令面板
2. **后台空间**：`/admin/*` 时侧栏切换为管理菜单（内容 / 社区 / 数据 / 系统 四组），底部「返回前台」；管理入口与区块仅 `admin`
3. **顶栏**：56px 下边框；左侧侧栏开关 + 命令面板入口（Ctrl/⌘+K），右侧语言 / 明暗切换；账户菜单统一收在侧栏底部用户区（个人主页 / 我的组织 / 管理后台 / 退出）
4. **内容画布**：列表页桌面（≥`lg`）用 `WorkbenchShell` 视口锁定（工具栏 + 列表内部滚动）；窄屏自然高度整页滚动。列表壳最小高度兜底：`ColumnLineList` / `PaginatedCardGrid` 320px、`LineList` 240px；团队 / 组织详情下半区最小 420px。内容页用 `PageShell`（最大 1360px 居中、自然滚动）
- 可见的悬停说明使用 shadcn TooltipHint，不给普通控件加原生 HTML title。表格纯文本溢出时自动显示全文；自定义单元格、卡片中的截断文字用 OverflowText，支持鼠标和键盘，不给未截断文字新增 Tab 停靠点。保留有语义的 iframe 标题与刻意隐藏的敏感值。
5. **导航回退**：不展示面包屑，层级回退由浏览器前进 / 后退承担；上下文内跳转仍遵守 §6.2 隔离规则
6. **命令面板**：可搜索全部前台 / 后台菜单与账户页；`↑↓` 选择、`Enter` 打开、`Esc` 关闭；选择后直达对应区块的规范列表页，不依赖父级重定向

### 2.4 响应式

- 断点按 Tailwind：`sm 640` / `md 768` / `lg 1024` / `xl 1280` / `2xl 1536`；`SplitPane` 内部用 `900px` 判断上下堆叠。新增布局优先复用，不另造值
- <1024：常驻侧栏隐藏，导航改 `ui/sheet` 左侧抽屉（284px / max 86vw）；<640：搜索入口收为图标按钮
- 表格窄屏策略：`ColumnLineList` 未显式传 `minWidth` 时至少 640px；像素定宽列较多时，按固定列宽加每个弹性列 160px 自动增宽，**横向滚动展示全部列**，不把列压到几像素；`Pager` 在 ≤640px 收起页码窗口（`sibling-count=0`）
- 有中英文表头或徽标的列表，数量、来源、校验、日期等列用可读下限与适度上限参与分配，标题使用剩余空间。短字段与表头按完整单词预留；长名称、完整 ID、邮箱仍可自然换行，不用省略号。
- 后台「提交查看」表格最小宽度为 1702px，固定列之外为「题目」列保留至少 224px；窄屏在列表内横向滚动。
- 后台「用户管理」表格最小宽度为 1120px，避免邮箱和角色表头重叠；题单详情 / 编排列表最小宽度为 640px，避免标题列被压窄。两者均在列表内横向滚动。
- 列表工具条：`SearchFilterBar` 搜索框窄屏独占一行，筛选项另起一行；≥640px 时按传入的 `searchWidth` 布局，`fill` 模式可占满当行剩余空间，不挤压搜索框让筛选项强行同行
- 团队 / 组织详情：摘要卡文本列至少 200px，操作按钮组窄屏独占一行；功能导航窄屏横排可横向滚动（`scrollbar-none`），按钮高 40px
- 主区滚动容器 `overscroll-contain`，避免移动端回弹；触控目标不低于 32px，导航 / 主操作按钮优先 40px

### 2.5 图片

站内 `/api/v1/files/` 地址统一经 `utils/image.ts` 的 `siteImageUrl` / `avatarImageUrl` 改写为 `?w=` 缩略档（96/192/384/640/960/1280，后端按档生成 WebP）：头像从 192 档起取（覆盖常见 72px 内 2x，列表 / 详情 / 个人主页复用同一 URL，避免切页重复加载）、题面 / 评论插图 960、轮播使用现有档位 `srcset`（384/640/960/1280）与布局 `sizes`，由浏览器按显示宽度及像素密度选择。Markdown 图片与列表图统一 `loading="lazy" decoding="async"`；轮播当前首图优先加载，其解码后才低优先级预取相邻海报（窄屏只预取下一张）。轮播圆点保留视觉尺寸，触控区至少 32px。**外链原样不改写。**

### 2.6 首屏与路由预取

- 路由按需加载，不在应用挂载后全量预热页面或编辑器。前台菜单 / 首页快捷入口仅在鼠标停留或键盘聚焦时预取相应列表；进入题库后才按题目行意图预热共用写题页。离线、后台标签、慢速网络或省流量模式不执行预测性下载；实际进入目标页面时照常加载，写题页下载与题目请求并行。
- 全局主题与默认字体保持同步加载；编辑器可选字体随异步编辑器组件加载，不进入首屏主样式。截断测量共享 ResizeObserver，文字变化在同一动画帧内批量更新；交互仍即时核实溢出。

## 3. 交互习惯

### 3.1 列表与工作台

- 页面结构：`WorkbenchShell` → `#toolbar` 放 `SearchFilterBar`，筛选条件（状态 / 类型）统一用 `ui/select` 下拉并与搜索框同行，**不用 Tabs 做筛选**（Tabs 仅用于详情页内容分区）→ `LineList` / `PaginatedTable` / `PaginatedCardGrid`
- 列表形态选择：**列驱动列表**（管理后台列表、提交、日志、明细）用 `ColumnLineList` / `PaginatedTable`（基于 `ui/table`）；**自由插槽的「一行一条」**用 `LineList` 无框横线壳；**网格浏览型实体**（团队 / 组织 / 比赛 / 广场）用 `PaginatedCardGrid`
- 列定义 `AppTableColumn<T>`（`key/title/width/align/cell`）；**禁止各页手写原生 `<table>` 或 `divide-y` 列表壳**
- 搜索统一**手动触发**：输入只同步关键词，点「查询」或回车才发起；清空（X）立即按空关键词重查
- 分页：`PaginatedTable` / `PaginatedCardGrid` 内置 `Pager`；页面只维护 `usePagination()` 的 page / pageSize / total，慢响应用 `beginLoad/isCurrent` 守卫
- 批量操作：`PaginatedTable` 支持可选 `selectable / rowKey / selectedKeys`（跨页保留勾选）
- 空态、加载、错误三态必须覆盖。列表空态容器统一 `.list-empty`（`main.css`：`flex:1` 撑满 + 双向居中），**禁止各页另写 `grid place-items-center`**
- 前台可见性展示：不单独占「可见性」列；题库「我的题目」仅对 `private` 在名称旁打小 tag，组织 / 团队列表仅对 `private` 打 tag；**后台管理列表仍保留独立可见性列**
- 题库列表「标签」列用 `ProblemTagBadge`（按标签 `color` 取描边 / 文字色），不拼成逗号 / 斜杠纯文本；标签列可在工具条勾选显隐，偏好写 `pigeonoj.problems.showTags`
- 题库列表作答状态列用 `renderSolveMark`（✓ 已通过 / ✕ 未通过 / — 未提交过），与题单 / 比赛题目列表口径一致；未登录恒显示未提交过
- 前台从题库、题单、正式/虚拟比赛、团队/组织题库、作业、错题本及最近提交的可访问题名进入写题页时，使用真实题目链接（`target="_blank" rel="noopener"`）打开新标签页，保留原列表筛选、页码及滚动。原本整行可点击的列表仍可点击整行并支持键盘 Enter/Space；不可访问题目无链接，错题本锁定确认及提交结果整行跳转保持原行为。管理编辑路由及已进入写题工作台后的内部导航保持原语义。
- 卡片列表：`EntityCard` 作整卡可点击外壳（支持 Enter / Space 与可见焦点环）。实体卡沿用简约范式：头部展示头像、名称及相关标签；如有描述，最多两行截断；底部展示元信息及由 `border-t` 分隔的时间行；**不放「查看 / 申请加入」行动文案、右箭头或重复徽标**
- 比赛 / 团队卡片统一极简结构：**头像在左，标题在右，状态 / 角色标签放在标题下方，不展示简介**；头部下方一行统计信息（图标 + 人数）：团队展示成员数，正式赛展示报名人数。个人中心的正式赛和虚拟赛复用同一个比赛卡片；虚拟赛取原比赛头像，未配置时使用默认比赛图标，展示本虚拟场次实际参加人数（不混入原正式赛报名人数），锁定卡片不显示人数。底部 `border-t` 时间行**右对齐**。比赛卡片不展示题数与已封榜标签
- 广场卡片第一行是**作者头像 + 昵称**，下面才是标题 + 单行简介（超出省略），语言作为标题行右侧小字；底部更新时间**右对齐**
- 正式比赛的「参赛标识」在共用创建表单按场开启，自定义填写要求；报名弹窗明确提醒会在本场榜单显示。公开 / 团队正式榜在昵称旁单列标识，后台和团队管理名单支持按昵称或标识查询。关闭时保留现有报名与榜单布局。
- 比赛卡片及前台比赛详情的状态标签只显示带色文本，不加圆点；赛后详情只保留标题下的「已结束」标签，右侧不重复提示。
- 比赛卡片**不展示题目数量**（赛前题目数属于未公开信息）
- 团队详情的作业页签以通用表格列表展示作业（搜索名称、状态徽标），管理者进入 `/teams/:teamId/homeworks/new` 布置作业。桌面左栏为自主组题（沿用团队题单选题器，支持跨页添加、去重、调序和删除）和组织题单（复用后台题单管理的分页表格，按名称搜索，单选，须拥有所属组织管理权限，组织题须先引用至团队）。右栏放作业名称、说明、时间和提交规则，窄屏改为上下排列；发布与取消放页头右侧。发布前确认，不创建团队题单。`/teams/:teamId/homeworks/:homeworkId` 为摘要卡 + 内容分区：概览（说明 / 我的进度 / 时间安排，桌面占满并内部滚动）、题目、提交记录，管理者另有成员成绩（沿用比赛榜单排版，按总分降序，同分并列，昵称查询保留原排名。展示排名、成员、通过数、总分、各题最高分和补交标记，未提交显示中点，悬停或聚焦题号显示题名，服务端每页 20 / 50 / 100 人，查询参数 member、memberPage、memberSize）；提交记录与比赛提交记录同构（题目 / 语言 / 状态筛选与完整列），成员截止前仅见本人提交，截止后及管理者可查看全员提交并按提交人昵称搜索；提交详情走子路由 `/teams/:teamId/homeworks/:homeworkId/submissions/:sid` 复用评测结果页，返回提交记录 tab；详情 tab 同步 URL query `?tab=`（默认概览不写）。写题页沿用 ProblemWorkbench，提交按钮显示「提交作业」。截止前的题解入口按作业配置显示；截止后也仅在裸题题解可读时开放，团队引用不额外授权读取题解。
- 后台团队详情在成员 / 题库 / 题单 / 比赛之外提供只读「作业」页签：作业名称 / 题目数 / 成员数 / 起止时间 / 补交 / 状态，支持名称搜索与分页；团队列表与详情摘要同步展示作业计数。
- 后台「内容 → 作业管理」按作业、团队、组织或布置人搜索，可组合筛选时间状态与补交规则。列表与团队作业页签均可进入作业详情，按编排顺序预览题目，或在「成员成绩」查看分页榜单。列表和详情共用设置弹窗，仅保存有改动的字段。已开始的作业锁定开始时间，已解散团队不显示编辑入口。
- 后台侧栏「系统通知」进入公告发布页。赛前管理页将基本信息和题目编排作为一级页签（`?tab=basic`、`?tab=problems`），旧的 settings 链接打开基本信息。编排列表随可用高度伸缩，点击已选题标题在新标签页查看题目，拖拽或上下移动后统一保存。比赛与题单编排标题悬停只变色。
- 后台「内容 → 虚拟参赛」按场次展示，支持按比赛、团队、参赛人、场次 ID 前缀搜索，按状态和分类筛选。详情页展示参赛名单、真实榜单与本场提交记录，榜单复用比赛排名表，提交记录按提交人、题目、语言、状态筛选，详情沿用后台提交查看。管理页不提供加入、改时或提前结束操作。
- 公开赛与团队赛写题页主提交按钮统一为「提交代码」；赛前根据 can_test 在确认框说明「测试提交」，携带 test_only=true。比赛列表中的提交记录和结果页标注阶段。
- 后台提交查看按提交入口展示来源和名称，关联任务列显示比赛名称、赛制和阶段或作业名称与补交标记，ACM 得分显示为横线。提交 ID 和题号支持完整 UUID 或 8 位短 ID（可带 #），与比赛名称、团队或组织名称组合查询。
- 提交状态筛选覆盖后端全部 10 个状态（`SUBMISSION_STATUS_VALUES`）：排队 / 评测中 / 通过 / 答案错误 / TLE / MLE / OLE / 运行时错误 / 编译错误 / 系统错误，不允许只列 3 个常见状态
- 比赛工具页赛程调整（`/admin/contests/:id/tools`，团队同构）：赛前提供「延迟开赛」一键档位（15 / 30 / 60 分钟），开始 / 结束 / 封榜整体后移、比赛时长不变、报名窗口不变；赛中 / 赛后提供延长结束时间
- **滚榜大屏**（`public/scrollboard.html`，`?contest_id=&team_id=`）：独立静态页，不进应用壳、不参与构建路由。**只支持 ACM**——IOI 比赛后台入口禁用（`ContestScrollboardCard` 显示 `scrollboardAcmOnly`），后端端点同样返回 3002。大屏形态对齐 ICPC 转播：纯黑底 + 灰色榜单行 + 题号列 + 单题格（通过显示罚时、未过显示错误次数、一血角标），每次从当前榜单末位往前选一支队伍：先蓝色聚焦，再从左到右逐题揭晓（封榜快照上的数字表示封榜期提交次数），某题通过并使名次上升时该行变绿飞向新名次，剩余题留到下次轮到这支队伍再揭。镜头只平滑居中蓝色聚焦行，不跟随绿色飞行行；没有进度条与底部聚光灯卡片，自动播放间隔为 0.5 秒。键盘 `→`/空格 下一步、`←` 上一步。`?mock=1` 用内置 ACM 演示数据（`teams`/`problems`/`seed` 可调）离线调版式；`npm run check:scrollboard` 用 jsdom 逐条推进校验「起点等于 `base_rows` + 终局等于 `final_rows`」，可加 `--fixture=<json>` 吃后端 `scripts/gen_scrollboard_fixture.py` 生成的真实数据包

### 3.2 反馈与确认

- 危险操作（删除、封禁、注销、退出团队、提交）先确认再执行；统一走 `utils/feedback.ts` 的 `confirmDialog`（Promise，底层 `ui/alert-dialog`）
- 命令式提示统一 `utils/feedback.ts`（`ui/sonner` 的 Toaster 承载）：`message.success/error/warning/info/loading`；**组件内不重复挂 Provider**
- 图标按钮必须带 `aria-label`（无障碍）；**悬停提示统一用项目 `TooltipHint`（`@/components/ui/tooltip`），禁止用原生 `title` 属性**（原生提示框样式不受控、与主题不一致）；列表行内图标操作统一用 `IconActionButton.vue`（内置 `TooltipHint` + 图标按钮样式，`tone` 控制普通/危险/正向）；不单靠颜色传递状态
- 全局确认框在退出动画结束后再释放标题和按钮文案；缺省按钮取当前语言。已选英文时先加载语言包，再挂载应用，避免首帧弹窗使用中文回退。
- **弹窗居中基准**：`Dialog` / `AlertDialog` 按 shadcn-vue 官方定位相对整个视口居中（`fixed top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2`），不叠加侧栏偏移规则；`--app-sidebar-width` 不参与弹窗定位
- 刷新按钮统一复用 `RefreshButton.vue`（icon-only 幽灵按钮，loading 自旋）；调用方直接 `@click="load"`

### 3.3 表单与按钮

- 每个操作区域最多一个主按钮；次要操作用 `outline` / `ghost`；危险操作用 `destructive`
- 工具条按钮统一 `size="toolbar"`（36px，与输入框 / 选择器同高）；对话框内操作保持 `size="sm"`，不用 `class="h-9"` 临时抬高
- 表单 `Label` 置顶；必填 / 范围用控件属性与提交前校验；提交按钮 loading 用 `Loader2` 自旋 + 禁用
- 表单内编辑器工具栏按钮（如 `MarkdownEditor` 的加粗 / 预览）必须显式 `type="button"`，避免默认 `submit` 误触发保存
- 弹窗用 `ui/dialog`（受控 `v-model:open`），必须有 `DialogTitle`（可 `sr-only`）；输入型确认（封禁原因、密码）在弹窗内完成
- 列表工具条的筛选开关统一用 `FilterCheckbox`（整行可点击），不用 `Switch`；配置编辑等非列表场景的布尔开关仍可用 `Switch`
- 详情页按任务拆 Tabs（共享 `ui/tabs`），禁止自造按钮组
- **创建 / 编辑表单页统一无框版式**：标题 + 细分隔线分区 + 字段下方提示。后台及比赛、团队 / 组织空间平铺滚动表单的整页操作放在页头右侧（次要在左、主操作最右）；页签 / 局部表单仅将保存放到自身标题右侧，比赛向导的取消与下一步也在页头，弹窗页脚和行内操作不变。不再用卡片外壳（`WizardShell` 已移除）。适用：比赛创建向导两页、题单新建 / 编辑、团队创建比赛 / 题单 / 引用页。出题向导三页统一不显示步骤条：导航 / 操作按钮收进标题栏（次要操作在左、主操作最右，如「上一步」/「保存并退出」→「下一步」），「验题与发布」与受邀验题页完整题面在上、代码工作台在下，随页面自然滚动，题面不单独滚动；受邀页复用同一个题面与代码工作台，不重复显示页面标题；普通做题页维持双栏；「样例与测试点」页的样例 / 测试点内容超过 8 行或 400 字时，卡片默认折叠为截断预览（只读），点「展开内容」才渲染完整可编辑的 textarea，避免大数据把页面拉长、拖慢渲染；样例折叠时不显示空白解释，展开后仍可填写
- **页头主次操作**：复用 `Button` 默认 36px 高、8px 间距、右对齐；窄屏自然换行仍右靠。主操作使用实底、放最右且至多一个；取消 / 返回 / 上一步 / 保存并退出等次要页头操作统一使用描边，禁用时保留边框。相关操作在授权已知后保持固定位置；无改动、未满足业务阶段条件或请求中时禁用而非消失；授权或初始状态未知只保留中性骨架占位，无权限不渲染写操作。提交期间禁止重复触发及冲突退出 / 刷新，`PageActionLabel` 仅在实际执行按钮显示等宽加载反馈；失败保留编辑，原确认弹窗、原生 form / Enter 语义和既有 i18n 文案保持。独立工具栏、卡片、行内按钮与弹窗仍按原组件规格。
- **设置页**（组织 / 团队设置、系统配置、首页配置）仿 shadcn 设置页：标题 + 说明 + 细分隔线 + 无边框表单（`space-y-8`，字段下方说明，后台和团队 / 组织空间保存按钮按上条放在对应标题右侧），**不再用嵌套 `rounded-xl border bg-card` 卡片包裹**
- 首页轮播海报输入区按编辑器可用宽度换行：窄时图片与操作同排，标题和跳转路径独占下方整行；宽时保留单行编辑布局。
- **系统配置**（`/admin/configs`）列表行右侧按配置类型直接渲染控件，不再统一放铅笔编辑图标：布尔用 `Switch`、枚举用 `Select`、数字 / 文本 / 密码用行内输入框（回车或失焦保存、`Esc` 还原），对象开关组展开为多个 `Switch`；Logo 用预览 + 「设置 / 更换 Logo」按钮、HTML 邮件模板用「编辑 HTML 模板」按钮打开弹窗。单行保存即时生效并就地更新该项（不整页重载闪烁），失败回退控件值并提示；站点域保存后刷新站点配置
- 团队 / 组织详情用「顶部摘要卡 + 下方功能卡」上下布局（操作与刷新按钮放摘要卡内），下方卡内左侧 `Button variant="ghost"` 竖排功能导航（窄屏横排置顶）、右侧内容区（各面板 `v-show` 懒挂载），不用横向 `TabsList`；两卡间 `mt-4`
- 选择成员 / 初始管理员统一用 `UserEmailPicker`：输入**完整邮箱**手动查询（按钮 / 回车），结果行点击添加、已选标签可移除；**不回退到手输 UUID**

### 3.4 代码展示与编辑器

- 只读代码统一 `common/CodeBlockView.vue`（封装 `ui/code-block`：语言标签 + highlight.js 同步高亮 + 行号 + 复制）；Markdown 里的 fenced code 由 `MarkdownView` 渲染后同步上色。语言映射 `cpp17 → cpp`、`python3.12 → python`、`java21 → java`、`sqlite → sql`，新增语言须在 `ui/code-block/highlighter.ts` 注册。行号采用每行显式两列网格（`--line-number-width` 按末行行号位数计算，`CodeBlockView` 传 `line-count`），不依赖 CSS subgrid，避免不支持的移动浏览器行号错位
- 编辑器字号 / 字体偏好来自用户资料（`editor_font_size` / `editor_font_family`），`CodeEditor` 统一消费，保存后即时生效；6 种等宽字体全部随应用打包（`@fontsource`），不依赖用户系统是否安装，连字经 `--cm-ligatures` 按字体选项配置（不要硬编码为关闭）
- 语言选择偏好写浏览器 `localStorage`（`pigeonoj.preferredLanguage`）：题目草稿 meta 优先，其次全局偏好；用户切换语言即更新，新开题目不再固定回 C++17
- `CodeEditor` 自身不设最小高度（`min-h-0`），由父容器给定；需要时在父级 `min-h-*` 声明，避免嵌套最小高度叠加导致相邻面板溢出
- CodeMirror 字体偏好经宿主 CSS 变量（`--cm-font-family` / `--cm-font-size` / `--cm-ligatures`）注入，变更后 `requestMeasure()` 重新测量；容器不设 `padding`、隐藏横向滚动条；keep-alive 返回与容器尺寸变化都要 `requestMeasure()`；不引入 minimap 等装饰，编辑区只保留代码本体
- `prefers-reduced-motion: reduce` 的全局降级必须同时设置 `animation-iteration-count: 1`，并关闭 CodeMirror `.cm-cursorLayer` 的闪烁动画，避免光标或加载指示以 `0.01ms` 周期高频循环（光标在降级模式下保持常亮）
- **首屏性能**：CodeMirror 只能经 `CodeEditor.vue` 异步壳加载，页面一律不要静态引入 `@/editor/*` 或 `CodeEditorImpl.vue`。策略：进入页面即异步加载（加载期间显示占位），不再区分桌面 / 窄屏，也无需点击触发。展示侧高亮用 highlight.js 同步渲染（纯 JS、无 WASM，避免异步后补导致的「先白后彩」闪烁）；`MarkdownView` / `CodeBlockView` 直接静态依赖 `ui/code-block/highlighter.ts`，提交详情 / 代码路由中的 `preloadCodeHighlighting` 为兼容旧调用保留的空实现，可继续并行调用但无加载开销

### 3.5 「题面 + 编辑器」双栏工作台

- 题面编辑器设置可选语言，默认 C++17、Python 3.12、Java 21、PHP 8.3，SQL 仅 SQLite，自选范围至少勾选一种且保持所选范围。详情、验题、邀请页共用语言选择器，在范围内恢复本题草稿和偏好。仅 SQLite 时样例及测试点卡片显示「提供 .out」，手工新增默认不勾选；显式勾选后允许保留空文件。题面沿用标准输入与期望输出，初始化 SQL 在原输入区高亮，可复制和导入，无输出文件时隐藏输出区。自测首次选择 SQLite 填入首个公开样例，可手工清空。提交详情沿用统一状态标签。
- 系统配置的沙箱页展示固定 1× 系统基准及各语言的时间、内存倍率，系统基准不作为可提交的语言。

- `SplitPane`：桌面左右独立滚动、分隔条可拖拽且比例持久化；<900px 自动上下堆叠。写题页开启 `snap`：拖入左右各 20% 边缘区吸附为单栏全屏，全屏后内容铺满，原细条把手浮在内容外侧留白正中（与内容、页面边界各留 4px），可直接拖回；不设恢复按钮、不响应双击
- `ProblemWorkbench`：左题面（`ProblemMetaBar` + `ProblemStatement`），右编辑器 + 自测控制台
  - **右栏高度固定**：窄屏 `h-[min(70lvh,640px)]`（`lvh` 取大视口，软键盘弹出不改变高度）、≥900px `h-full`；编辑器宿主 `min-h-0 flex-1`，CodeMirror 高度链在固定区域内闭合。窄屏**不要**用自然高度，否则拖控制台会让页面越拉越长
  - 编辑器宿主窄屏用 `h-[clamp(220px,42vh,300px)]` 给 CodeMirror 确定高度；只写 `h-full` 时上层为 auto，CodeMirror 的 `height:100%` 会塌成 0（只剩边框）
  - 工具行：「语言」靠左、「我的提交 / 题解」靠右；「自测运行 / 提交」放进下方控制台标题行；右栏窄于 460px（容器查询）时工具行与控制条按钮只留图标，文字标签隐藏且按钮保留 `aria-label` / `title`；控制条「自测运行」用 Play 图标、「提交代码」用 Send 图标，收起态也始终可见
  - 样例区「标准输入」旁提供「导入到自测输入」按钮（仅 `ProblemWorkbench` 开启，`ProblemSamples.allowImport`）：点击把该样例输入写入自测输入框并展开到「自测输入」分区
  - 自测控制台常驻编辑器下方：顶部中央 64×14 凹口把手（单击开合、按住拖拽调高，位移 <3px 视为单击；不显示把手悬停提示、不响应双击复位；方向键 / Home 微调与复位），默认展开 520px、拖拽下限 140px（展开时沿用上次高度，含手动压缩后的较小值，不强制抬到固定下限）；上限统一为「右栏可用高度 − 工具栏 − 64px 编辑器残留」（拖拽与展开必须同一口径，否则窄屏展开会把拖拽保存的高度压小并写回 localStorage，看起来像「高度没记忆」）；收起态只留约 47px 控制条；点当前已展开的 tab 会收起面板；控制条内 tab 后紧接「自测运行」，右侧「提交代码」**必须始终可见**（控制条允许换行）；高度按 px 持久化到 `pigeonoj.problems.consoleHeight.v2`，拖拽 / 键盘 / 展开 / 切 tab / 自测 / 窗口自适应引起的变化都要写入，保证再次打开沿用同一高度；容器首帧测量只记录基准、不压缩；控制台输入区聚焦（移动端软键盘）期间冻结高度
  - CodeMirror 在 ≤640px 自动开启换行（`EditorView.lineWrapping`）
  - 题目上下文统一用 `buildProblemContextRoutes`（`router/routes/problemContextRoutes.ts`）生成一棵子树：无 title 的分组节点 + 默认子路由写题页（`ProblemDetailView`）+ `submissions/:id` 评测 + `solutions...` 题解。题库 / 题单 / 比赛 / 团队 / 团队题单 / 团队比赛 / 组织 / 错题本以及个人中心最近提交和比赛记录下的题目都走它，禁止再逐条手写 problem/submission/solutions 路由（避免重复与面包屑错位）。面包屑仍由各 `ProblemContextDef.contextParents` 声明上下文详情链；题解列表 `keepAlive`、比赛题解 `contestGate` 由工厂统一带上
- 提交历史经 `MySubmissionsDialog` 懒加载分页（`sm:max-w-[760px]`、高 `min(72vh,520px)`），行点击进入上下文内评测结果页。受邀验题留在 `/verify/:token/submissions/:id` 并复用同一个结果页组件；仅该上下文的本人结果请求携带 `X-Verification-Invite` 请求头，普通结果入口不携带邀请凭证。
- 题目编辑页按字段与加载基线做 diff：仅 `PUT /problems/{id}` 变更字段，无改动不发更新请求；加载/错误态使用整页 `min-h-full` 弹性壳 + `.list-empty` 双向居中，编辑类页面首次加载不得用固定高度容器把加载指示器顶在页面上方
- 题目预览与评测结果同为 `PageShell` 无框分区：标题 + 灰色说明 + 细分隔线，刷新 / 返回放页头，统计用纯文本，代码与测试点各自成段；评测结果在状态行下方以 `UserProfileLink` 展示提交人（取详情响应 `user_id` / `nickname`），窄屏自然换行不隐藏

### 3.6 可访问性

- 图标按钮必须有可见文字、`aria-label` 或 Tooltip；弹窗焦点留在弹窗内
- 状态标签含文本；键盘可聚焦；命令面板 / 弹窗支持 `Esc` 关闭

## 4. Markdown

- 渲染统一 `MarkdownView`（默认 markdown-it `html:false`；题面 / 官方题解等受管内容通过 `enable-html` 开启 HTML，仍经 DOMPurify 严格白名单 + KaTeX）
- LibreOJ FPS 的预渲染旧版 KaTeX HTML 会由 `upgradeLegacyKatex()` 优先抽取 LaTeX 源并用当前 KaTeX 重新渲染；无法抽取时回退到 `scriptstyle` / `baseline-fix` 兼容 CSS，再经 DOMPurify inline-style 过滤
- 编辑统一 `MarkdownEditor`（textarea + 工具栏 + 写 / 预览切换 + 粘贴 / 选择图片上传）；存储为 Markdown + sanitized HTML 子集
- 比赛基本信息的比赛说明编辑器固定内容区高度为 320px（编辑与预览等高，长内容内部滚动）；比赛公告的桌面卡片与移动全屏弹窗沿用填满剩余空间模式，切换预览不改变高度。
- 评论输入用 Tiptap 所见即所得（`@tiptap/vue-3` + `tiptap-markdown`）：图片内联在文字流，提交仍输出 Markdown；展示统一 `renderCommentMarkdown`（图片仅允许站内 `/api/v1/files/`，外部图床退回 alt）
- 插图：`POST /files/upload/image`（登录用户，≤5MB）；Markdown 正文和编辑器预览共用图片显示约束，宽高最多 400px、宽度不超过内容区，保持比例且不放大小图；不修改原始图片文件
- **禁止对用户可控内容直接 `v-html`**（仅 `MarkdownView` / `renderCommentMarkdown` 内部经白名单渲染）；社区评论 / 题解 / 广场保持 `html:false`，不得传 `enable-html`；题面 HTML 允许标签见 `docs/problem-formats.md`

## 5. 国际化

- 所有用户可见静态文案位于 `src/i18n/locales/`，使用 `t('key')`；**禁止硬编码自然语言**
- 每个 key 必须同时提供 `zh-CN` 与 `en-US`；`src/i18n/keys.spec.ts` 扫描模板 / 路由中的静态 key，缺失即测试失败
- 覆盖范围：路由标题、导航、按钮、表单标签与 placeholder、表格列、状态字典、筛选项、空状态、弹窗、Toast、兜底错误、CSV 导出表头

## 6. 路由与导航

- 「账户设置」可选填「学校 / 机构」，最多 80 字符；填写后在本人及公开主页的资料卡底部以纯文本展示，位于注册时间上方，留空保存会清除且主页不显示该行。
- 公开个人主页和本人主页共用四张统计卡、左侧题海星图、右侧双环图布局。公开页仅使用公开汇总展示提交分布和近一年活跃日分布，保留关注功能。统计成功加载且没有提交记录时，两者均显示未着色的题海星图和总计为 0 的中性环图；本人页不虚构标签或语言分布，仍保留原有无统计提示。首次加载和失败与真实零值区分，后台刷新保留已加载的数据。公开个人主页的「公开题解」和「广场帖子」列表撑满右栏剩余高度，分页靠底，空态在列表区域内居中。长列表在分页上方滚动。

- 展示用户身份时，昵称与头像均可访问公开主页。用户链接遵循 §6.2 的上下文规则。后台始终走管理员路由，用户管理原地址 `/admin/users/:id`、前台独立主页 `/users/:id` 保持可用。新增入口复用 `UserProfileLink`，只使用现有用户标识，不按昵称猜测用户。团队管理、举报、比赛提交列表直接使用响应中的 `creator_id`、`reporter_id`、`user_id`，无需额外查询详情。已删除评论和缺少用户标识的记录保持静态。点击链接不触发行操作。用户选择器在新标签页打开主页以保留表单，账户菜单和头像上传保持原操作。用户链接悬停仅变色（`hover:text-primary`），不加下划线。

- 一级侧栏是业务区块入口；子路由激活时一级菜单保持激活。桌面和移动侧栏共用 `activeMenu()`，优先使用可见菜单中的 `meta.activeMenu`，未指定时按完整路径段做最长前缀匹配
- 对象上下文页面（创建题目、编辑、提交详情、评测结果）标记 `meta.contextPage: true` + `meta.hidden: true`；归属工作台用 `breadcrumbParent` 声明
- 路由标题 / 菜单标题设 `meta.titleKey`，由 i18n 生成；无 `titleKey` 的路由不得进导航目录
- 原比赛结束且已解冻或无封榜时，符合权限的登录用户可创建虚拟比赛。同一原赛已有本人已加入且未结束的场次（已预约或进行中）时，入口只显示「继续参赛」，打开原场次。创建弹窗支持立即、5 分钟后、10 分钟后或自定义日期时间，预约时使用 DateTimeField、本地时区和自动计算的结束时间。已加入用户在赛前和赛中点击比赛标题旁的分享图标直接复制链接，浏览器不支持时提供手动复制。只复制公开赛或团队赛详情路径及 `?virtual={sid}`，个人中心、题号及提交 ID 不进入分享链接。打开链接不会自动加入。
- 比赛主页说明与公告为空时，在各自卡片标题下方的剩余空间居中；正文从顶部开始。公开赛与团队赛的管理总览、基本信息、真实榜单和编排列表初次加载均显示对应布局的骨架，保存等操作保留按钮内反馈。
- 虚拟赛复用正式比赛加载骨架、页头、倒计时和主页 / 题目 / 榜单 / 提交记录组件，不提供返回和提前结束按钮。服务器校时，赛前或未加入仅显示主页和参赛须知。场次内 query 的 view 切换内容，task 与 record 进入写题和本场允许查看的评测详情；提交列表按服务端 own/all/denied 范围展示，赛后支持昵称搜索。复用组件仅消费虚拟场次数据，不能通过历史回放榜单单格查看原赛选手代码。榜单支持本场和历史回放，封榜期仍更新自己成绩。编辑器草稿按场次隔离，不展示往次解答、题解或标签。结束后可去原比赛补题。个人中心比赛记录按正式和虚拟筛选，并显示预约、进行中和结束状态。
- 比赛详情的内容分区 tab（主页 / 题目 / 榜单 / 提交记录）同步到 URL query `?tab=`，切换 tab 用 `router.push`，浏览器回退可回到上一个 tab；不可见 tab 回落主页用 `router.replace`，不污染历史。倒计时仅触发边界详情刷新，tab、正式提交、榜单单格与比赛题解入口按服务端有效阶段或能力快照展示，不使用设备时钟直接推导权限。进入比赛题解时重新读取比赛阶段；写题页公告轮询发现阶段改变时刷新题面权限及元数据，不覆盖编辑中的代码。
- 虚拟赛点题在新标签页打开同一比赛上下文下的独立写题工作台，原标签页保留本场题目列表。旧的 task 深链在核对场次和题号后跳转到独立页；写题按钮文案、专属提交接口和场次草稿不变，提交成功后像正式赛一样进入独立评测页，只通过本场虚拟赛接口读取结果。写题页的「我的提交」仍打开本场提交记录。
- 团队详情的内容分区（成员 / 题目 / 题单 / 比赛 / 邀请 / 设置）同样同步 `?tab=`：默认成员 tab 不写 query，切换用 `router.push`；邀请 tab 对非管理者不可见，回落成员 tab 用 `router.replace`；深链不可见 tab 在团队加载完成后校正；团队信息区块仅团队管理者可见，设置 tab 对普通成员保留退出入口
- 全站赛与团队赛的「提交记录」在比赛期间向已报名选手显示本人记录及详情，并注明赛中只显示自己的提交，不显示昵称搜索。比赛结束时，停留在该标签页的选手自动加载赛后可见记录；榜单及封榜不变。
- 正式、团队和虚拟比赛的题目自测使用各自比赛上下文端点，校验当前场次、题目和权限，不扩大题库自身的可见范围；正式提交仍使用各自比赛端点。
- 团队题单的排行榜、提交列表和详情只展示本团队的练习提交。题目列表中的个人通过状态仍按个人做题历史展示。
- 团队题单详情的内容分区在「信息 / 题目列表」基础上增加「排行榜」与「提交记录」：排行榜对团队成员可见，按用户总分排行，列依次为排名 / 用户 / 总分 / 各题分数（题号 1..N 随题目数量递增，无搜索），成员走服务端分页；总分与题号列之间加竖向分隔线；提交记录仅团队管理者可见（非管理者不渲染该 tab，后端同权二次校验）；tab 同步到 URL query `?tab=`（默认信息 tab 不写），切换与权限回落统一用 `router.replace`，避免历史栈堆积；提交记录可进入团队题单提交详情路由看到代码与逐测试点，该详情面包屑返回带 `?tab=submissions`
- 组织详情的内容分区（成员 / 团队 / 题库 / 题单 / 设置）同步 `?tab=`：默认成员 tab 不写 query，切换用 `router.replace`；预设题单 tab 对组织成员可见，新建 / 编排 / 下线按钮仅 `org_admin`（站点 admin 同权）；预设题单创建 / 详情 / 编排路由挂在 `/orgs/:orgId/sets/{new,:setId,:setId/arrange}`，面包屑返回 `?tab=sets`；预设题单详情与后台题单详情统一复用题单详情/编排页（左栏题单说明 + 右栏题目列表）；预设题单普通成员只读（不显示增删编排），点题目进入只读预览；后台题单管理点击一律留在后台子路由（组织题单以 `?org=` 走组织端点、不跳前台）；题目列表服务端分页（`page/page_size`，进度改用后端全量 `solved_count/items_total`）；编排为本地草稿 + 顶部统一保存：拖拽 / 增删只改当前页草稿（脏态在标题栏提示），保存时按页批量提交（`PUT .../items/batch`，删除 / 本页重排 / 末尾追加一次落库，不触碰其他页）；题目固定每页 20 条，切换分页时若存在草稿先保存，离开页面拦截未保存更改；全量 `PUT .../items` 仅保留为批量替换接口
- 团队题单页工具栏对团队管理者提供「从组织导入」按钮：团队未归属组织时禁用并提示；点击弹窗按来源组织列出可选预设题单（同一来源只可导入一次），确认后一键复制为团队题单并跳转详情；团队题单列表 / 详情用彩色 `ToneBadge` 标注「来源：XX 组织」，不新增 hex 色
- 榜单题目列优先使用已返回的成绩单元格；排名为空时使用当前用户经服务端授权的比赛题目编排生成 ACM / IOI 表头，赛前仅管理角色可见。无题列时选手名和参赛标识弹性分配余量，表头与空态铺满；多题保留原横向滚动。
- 榜单顶部固定「我的成绩」附加行（`BoardOut.me`，后端按当前用户单独附加、不写入共享缓存）：展示本人排名、各题提交次数 / 得分 / 罚时，并以克制的「我」标签与浅色行底标识，不与原榜行合并、不参与分页计数；封榜前展示真实排名，封榜后与共享榜单同源、只展示封榜时刻的成绩，**不暴露封榜期真实成绩**；普通榜封榜后读只读快照并停止轮询，后台真实榜（`reveal`）进行中 / 封榜期继续 15s 轮询实时榜；后台工具页「榜单操作」与后台比赛列表提供「真实榜单」入口，打开后台独立页 `/admin/contests/:id/board`（团队赛 `/teams/:teamId/contests/:cid/board`），不跳前台比赛详情；前台团队赛详情的管理菜单也提供「真实榜单」入口，打开团队独立榜页；后台比赛列表对团队赛同提供真实榜单入口，走全站端点；均为管理角色专用，后端二次校验
- 个人中心 `/user`（`hidden`，入口在侧栏底部账户菜单）：**布局、tab、主页内容与点击跳转全部以 §6.3 为准（契约级，违反即回归）**；旧「进入 /user 切换独立侧边栏 / 资料概览卡 / PageShell fill 参加的比赛」规则已作废，不得再按旧版实现
- 首页标签采用「站点名 - 算法刷题与编程竞赛平台」，默认中文标题与 `index.html` 一致，其他页面沿用「页面标题 · 站点名」。首页摘要与 Open Graph、Twitter、WebSite 和 Web Manifest 描述同步更新。
- 默认图标统一使用多尺寸 `/favicon.ico`，后台配置有效的 `site.logo` 时动态覆盖，清空后恢复。保留 `/favicon.png` 和 `/apple-touch-icon.png`。
- 站内品牌标记优先显示后台配置的 Logo；未配置、地址格式无效或图片加载失败时，自动展示构建内嵌的默认鸽子图标，不依赖对默认 PNG 静态地址的单独请求。
- `nginx.conf` 对这三个图标路径做精确匹配与短缓存，缺失文件直接 404，不能回退到 `index.html`；`.ico` → `image/x-icon`

### 6.1 页面实例缓存

`AppLayout.vue` 对 `router-view` 采用插槽分流：`meta.keepAlive: true` 的页面进 `<KeepAlive>`（key 为 `route.path`），从上下文页返回时保留筛选、页码与已加载数据；`:max=8` LRU 兜底；缓存 key 绑定当前登录用户 id，登出 / 换号后整体作废。滚动容器是 `main`，每次导航重置到顶部。`route.path` 已包含动态参数，足以区分不同资源；**query 变化不重建页面实例**（比赛 tab、URL 筛选等只改 query 的交互不会触发重新挂载）。

列表搜索、筛选与分页状态统一通过 `composables/useListQuery.ts` 写入 URL query（键名稳定且与列表语义一致，到 API 参数的映射由页面负责）：用户主动查询 / 切换筛选 / 翻页用 `router.push` 记录历史，浏览器前进 / 后退回填状态并重拉受影响的列表；默认值从 URL 省略，保留 `tab` 等无关 query，弹窗与勾选态不写入 URL。

- **缓存**：各列表 / 工作台（题库、题单、比赛、团队、组织、广场、管理后台列表与在线用户）
- **不缓存**：所有详情页、编辑页、上下文写题页、评测结果页、题目预览、邀请页、个人中心子页内容（主页 / 社交 / 设置 / 提交详情等）。`/user` 的外层壳例外：`AppLayout` 固定 `viewKey='/user'` 并纳入 keep-alive，切 tab 不得重建外层壳（见 §6.3）
- 评测结果页每次进入重新请求，不依赖 KeepAlive；在线用户列表的轮询仍须在 `onDeactivated` 暂停、`onActivated` 恢复
- 写题代码不依赖页面缓存：按「用户 + 题目 + 语言」经 `useCodeDraft` 持久化到 localStorage
- 新增页面默认不缓存，仅列表 / 工作台可声明 `meta.keepAlive`

- 本人提交页首次加载和手动刷新读取完整详情。自动轮询只请求 `GET /submissions/{id}/status`，进入终态后补取完整结果。比赛、题目管理、团队题单等独立详情页保留原权限与请求路径。
- 后台服务器状态页在进程区展示近 5 分钟最新 10000 次请求的平均耗时、P95、P99 和采样时数据库连接占用 / 上限。

### 6.2 路由上下文隔离（契约级）

同一资源被多个上下文复用时（题目详情 / 评测结果 / 预览 × 题库、题单、比赛、团队），每个上下文拥有**独立路由实例**，上下文内所有导航与交互必须封闭在本上下文内，**禁止把用户带离当前业务上下文**。

实例：题库 `/problems/:id`、题单 `/problem-sets/:setId/problems/:problemId`、比赛 `/contests/:cid/problems/:problemId`、团队 `/teams/:teamId/problems/:problemId`、团队题单 `/teams/:teamId/sets/:setId/problems/:pid`、团队比赛 `/teams/:teamId/contests/:cid/*`、管理后台 `/admin/problem-sets/:id/problems/:pid/preview`。

1. **上下文路由独立**：每个上下文在自己的 URL 前缀下声明路由（页面组件可复用），紧随其列表 / 详情路由之后
2. **禁止跨上下文跳转**：进入下一层、返回上一层、提交后跳转都必须落在本上下文内
3. **组件复用取参**：按「上下文参数优先」取参（如 `route.params.problemId ?? route.params.id`），内部链接基于上下文动态构造（如评测结果基路径 `submissionsBase`）
4. **配套后端上下文端点**：上下文内读写调用本上下文的专属端点，不跨模块直调（见 `contracts.md` §3.4）
5. **面包屑真实层级**：`breadcrumbParent` 支持函数动态解析路径与数组多级父链，中间级必须可点击回跳；比赛 / 团队顶级列表与详情平级，声明 `meta.breadcrumbSkip` 不进入面包屑。比赛题目页的「比赛详情」回跳必须带 `?tab=problems`（提交结果带 `?tab=submissions`），回到当前比赛上下文而不是公共列表
6. **管理端只读隔离**：管理后台浏览页点击资源仅打开只读预览，管理操作收敛在 `/admin`。后台比赛编排的已选题名在新标签页打开当前比赛下的只读预览（`/admin/contests/:cid/edit/problems/:problemId/preview`），不切换至题目管理，原标签页保留未保存的编排草稿。

#### 6.2.1 关联页面与导航归属

- `router/routes/relatedPages.ts` 的 `withRelatedPages` 在注册阶段按路由模板匹配最具体的业务根，兼容详情 `:id` 与下级 `:teamId`、`:cid` 等参数别名，写入 `meta.context` 和 `meta.activeMenu`。导航归属只用于展示和生成路径，权限仍由现有角色、比赛题解守卫与服务端校验。组织和个人中心不新增侧栏入口。
- 昵称、头像与表格渲染函数均复用 `UserProfileLink`。用户、题解和帖子链接通过 `router/contextNavigation.ts` 生成，保持完整页面、原生链接和前进后退，不复制来源 query。浏览器返回时由原页面恢复 URL 中的筛选、分页和 tab。
- 关联页面在业务根下平铺。例如 `/admin/submissions` → `/admin/submissions/users/:id` → `/admin/submissions/solutions/:id` → `/admin/submissions/users/:id`，始终选中提交查看。后台复用管理端题解与广场详情。真实榜单的提交在 `/admin/contests/:cid/submissions/:sid` 查看，举报题目进入 `/admin/reports/problems/:problemId/preview`。
- 前台保留题库、题单、比赛、团队、团队题单、团队比赛、组织、组织题单、广场和个人中心各自的业务根。以团队赛为例，用户、关联题解、帖子分别位于 `/teams/:teamId/contests/:cid` 下的 `users/:id`、`solutions/:solutionId`、`posts/:id`。比赛关联题解仍带 `contestGate`，团队题解只读。由写题页进入的题解继续走原题目路由树。
- 个人中心的全站赛和团队赛详情下，题目、评测、题解及提交仍在原比赛路径下，复用比赛 API。显式进入管理工具及复制公开比赛链接保留既有语义。新增上下文同时补充 `router/contextNavigation.spec.ts` 的连续导航、直达和权限用例。

### 6.3 个人中心（/user）布局与跳转契约（契约级）

个人中心是全站唯一允许的「左资料 + 右内容」两栏工作台。改动前必须逐条对照本节；违反任一条视为回归，不得以「临时调整/美观优化」为由绕过。

**壳与布局**

1. `/user` 必须左右两栏：左栏**整列撑满**工作台高度（`WorkbenchShell` 视口锁定，不是浮起小卡片），右栏为内容区。**禁止**上下布局、顶部横排资料，或在内容区再套第二根左侧导航。
2. 页面顶部**不显示**「个人主页」等重复标题；`WorkbenchShell` 不传 `title`。
3. tab 位于右栏顶部并**贴左**（`justify-start`），必须用 `ui/tabs` 的 `Tabs / TabsList / TabsTrigger`，禁止手写 tab / 按钮组。顺序固定：主页 → 最近提交 → 比赛记录 → 社交 → 错题本 → 资料 → 安全 → 登录设备。
4. 左栏只放资料，不承担导航：头像（点击换头像；未上传时用 `BaseAvatar` 默认用户图，**不得用昵称 / 邮箱首字母生成**）、昵称、角色 `Badge`、签名、8 项指标行（已通过 / 总提交 / 通过率 / 活跃天数 / 错题本 / 参赛 / 关注 / 粉丝）、底部邮箱与加入时间。
5. 一律使用 shadcn-vue 标准组件（`Card / CardContent / CardFooter / CardHeader / CardTitle / CardDescription`、`Tabs`、`Avatar`、`Badge`、`Separator`），禁止用原生 `div/header/button` 手拼卡片头与按钮样式。

**主页内容**

6. 主页为「左热力图 + 右（上标签分布、下语言饼图）」两栏；热力图必须 CSS Grid 自绘（53 周拆上下两段放大），不引 ECharts；语言分布用 `conic-gradient` 饼图。
7. 「最近提交」必须是独立 tab `/user/submissions`，用 `PaginatedTable` 分页（默认 20，可选 20/50/100，页码与页大小同步 URL query），不得塞回主页。
8. 「比赛记录」必须是独立 tab `/user/contests`，复用比赛卡片网格与搜索分页。

**点击与跳转（不得跳题库 / 顶层）**

9. 最近提交：**题目名点击进入 `/user/problems/:problemId` 写题子路由**（由 `buildProblemContextRoutes` 生成，含评测/题解子树，提交后落在 `/user/problems/:problemId/submissions/:id`）；**整行点击进入 `/user/submissions/:id` 提交详情子路由**（`SubmissionView`，面包屑回「最近提交」）。两者都必须留在 `/user` 路由树下，**禁止跳 `/problems/:id`、`/teams/...`、`/orgs/...`、`/contests/...` 顶层**。错题本与最近提交共用 `GET /users/me/problems/{problemId}`，按本人交互记录和当前权限校验。自测和交题使用同一入口下的 run-code 与 submissions，始终为个人练习。最近提交展示来源，锁定时仅展示占位提示，题解入口依赖 can_view_editorial。题目管理提交仅 can_view_code 为真时可进入详情。列表项 `locked=true` 时禁用题目跳转，错题本以单行灰色锁定提示和最右侧移出图标展示，最近提交保留整行查看本人提交的入口。
   个人写题入口复用写题工作台，沿用普通写题的「提交代码」按钮与确认框，提交归属由当前入口确定；团队题单的「个人进度（全部来源）」与「团队排行榜」采用不同口径，不因个人练习而改变团队成绩。所有写题入口的主提交按钮（含赛前测试、作业、虚拟赛及验题）统一为「提交代码」；确认框及评测结果标签仍体现实际场景。
10. 比赛记录：正式与虚拟比赛记录的 `locked=true` 卡片仅显示名称、时间和锁定提示，不可进入。可访问的全站赛 → `/user/contests/public/:id`；团队赛 → `/user/contests/team/:teamId/:cid`。两者都挂在 `/user` 路由树下、声明 `contextPage` 全屏，面包屑回 `/user/contests`；禁止直接跳 `/contests/:id` 或 `/teams/:teamId/contests/:cid` 顶层。
11. 资料设置 `/user/profile` 必须是单列表单：**不得**再放左侧头像卡片（头像编辑只在主页左栏），邮箱 / 是否验证 / 注册时间作为表单顶部一行。

**状态与缓存**

12. `AppLayout` 对 `/user` 子路由固定 `viewKey='/user'` 并纳入 keep-alive，切 tab 不得重建外层壳；`/users/me/stats` 与关注 / 粉丝计数结果按用户内存缓存，切 tab 或短暂重建不得出现左栏指标「先空后填」的闪烁；关注 / 取关后刷新计数。
13. 统计口径：`GET /users/me/stats` 排除验题、按 `Asia/Shanghai` 切日；数据只能来自现有表（submissions / 题目标签关系 / 错题本 / 比赛报名），禁止为展示造 mock 数据。
14. 「社交」必须是独立 tab `/user/social`：内部用 `Tabs` 切换「我的关注 / 我的粉丝」（`?view=followers`，默认不写）；列表统一用 `LineList` + `SocialUserRow`，分页与昵称过滤走服务端（`GET /users/{id}/following|followers`）；「查找用户」使用 `Dialog` + 防抖搜索（`GET /users/search`），关注 / 取关统一 `FollowButton`（先更新本地状态，失败提示）；社交页不声明 `keepAlive`。

## 7. 组织与社区

- **组织中心**：入口固定在侧栏「组织」；`/orgs/mine` 列表 + `/orgs/:orgId` 详情（成员 / 组织团队 / 组织题库 / 设置）。组织题目路由固定 `/orgs/:orgId/problems/...`，读题 / 交题 / 自测全留在组织上下文；组织题编辑页依赖 `GET /orgs/:orgId/problems/:pid` 返回的完整 `ProblemDetail.can_manage`（端点不得降级为摘要，否则可编辑的组织题会被误判「无权限」），可见性固定 `org_visible`、不展示可见性选择器。组织题仅组织成员（与 admin）可见可引用：团队管理者非组织成员时，引用候选不返回组织题、源题裸路径 2003；团队引用成功后团队题库直接展示该真实题（内容 / 测试点实时读源题），不再生成团队壳行或维护团队可见性
- **团队题目只读**：团队题库列表不展示编辑 / 归档操作，团队上下文编辑向导（题面 / 样例 / 验题）不开放；团队内仅保留读题 / 交题 / 自测，保存写入由后端统一返回 2003
- **团队创建**：唯一入口为组织详情「创建团队」
- **社区**：题解页随题目上下文挂载（各上下文各自的 `/solutions/*` 路由），官方题解收口题解页 Tab；题解分享列表用 `LineList`（作者头像 + 标题 + 摘要 + 作者 / 日期 + 评论数，行间横线，非表格）；广场 `/plaza` 列表 / 分享 / 详情，编辑 `/plaza/:id/edit` 为详情下级路由（当前内容为广场内容；旧前台 `/codes` 链接重定向到 `/plaza`）；评论与举报统一 `CommentThread.vue` / `ReportDialog.vue`。题解创建、编辑、删除、举报、评论区是否挂载及是否允许发表评论均消费后端返回的当前操作能力（团队上下文仍只读）；仅具赛后题解读取权限而无裸题权限时，不加载评论或显示无权操作。评论区按需加载评论组件，详情页进入时预取其 chunk；加载中用评论骨架屏（`CommentThreadSkeleton.vue`）过渡，列表淡入，头部「写评论」按钮文案固定不变（开合只切换输入条）。评论保持两级结构：每条回复也可「回复」，仍归属同一一级评论并显示「回复 @对方」，被回复回复已删除时显示已删除占位，通知发给被回复者。
- **管理治理**：`/admin/orgs`、`/admin/solutions`、`/admin/plaza` 分别负责组织、题解、广场内容；题解预览弹窗内可直接治理评论

### 信箱

登录后导航栏信封进入 `/inbox`，默认互动通知，`?unread=1` 仅看未读。通知只在信箱子路由 `/inbox/posts/:id` 或 `/inbox/solutions/:solutionId` 打开原文，用户主页和编辑页也保持信箱上下文，不切换至广场或题库。通过 `?comment=<id>` 将对应楼层和回复提到评论区首条，并自动滚动、高亮定位；普通访问仍按原顺序显示。已下架或不可见内容不提供跳转。系统通知位于 `?tab=system`，支持只看未读、单条已读和本栏全部已读。团队申请通过后可进入团队，举报结果只展示处理结论和内容类型。私聊不提供举报入口，拉黑和消息设置仍可使用。前台信箱不提供发布入口。站点管理员在后台侧栏进入「发布公告」页面（`/admin/announcements`），与系统配置共用 PageShell 的宽度和边距，页面充满可用高度，长正文和窄屏内容在各自区域内滚动而不显示滚动条。使用无框分栏表单填写标题和正文，宽屏右侧查看发送范围和实时收件预览，二次确认发布时向当前正常及冻结账号发送。公告以纯文本展示。
`?tab=chat&peer=<用户 ID>` 打开会话，桌面分栏，窄屏切换列表和详情。公开主页的「关注」和「发私信」同排等宽，使用 sm 按钮和同尺寸图标，本人主页隐藏这组操作。信箱昵称搜索也可发起私信。Enter 发送、Shift + Enter 换行，输入法组词期间不发送。私信、广场和题解评论共用 `RichComposer`（Tiptap）及 `MessageComposer` 工具栏，表情网格在组件内常驻并按需显示，选中表情后插入光标处或替换所选文字；私信、广场评论和题解评论（含回复）的工具栏都只保留表情和图片，发送或发布按钮仍保留。私信支持图片选择、拖放和粘贴截图，草稿使用本地预览，发送时只上传仍在正文中的图片。`PrivateContent` 使用 `renderCommentMarkdown` 私信模式，禁用 HTML 和用户指定的图片 URL，按可见范围鉴权获取附件，通过临时对象 URL 展示并支持点击放大。陌生人达到三条上限时禁用编辑并提示等待回复。会话头部右侧使用「…」菜单收纳关注 / 取消关注（对方关注本人且本人未关注时显示「回关」）和拉黑 / 解除拉黑，关注与拉黑状态随会话历史返回，拉黑前二次确认。消息设置 `?tab=settings` 使用 Switch 管理互动通知，RadioGroup 选择收信范围。设置可还原或保存，设置页占满信箱内容高度，黑名单独立分栏并分页，解除拉黑立即生效。
消息设置首次加载保留两栏卡片和真实标题 / 说明，开关、单选项使用轻量 `Skeleton` 占位，黑名单区显示加载指示；私信首次打开保留会话头部（列表或搜索已提供对方信息时直接展示头像和昵称，右侧保留更多菜单占位）与输入区外框（仅表情、图片和发送按钮占位），消息区显示加载指示。后台刷新保留已经显示的内容。
总数 30 秒刷新，互动通知、系统通知和会话列表 15 秒，打开的会话 4 秒增量拉取，页面隐藏时暂停，恢复可见或聚焦时刷新。

## 8. 共享组件

| 组件 | 用途 |
| --- | --- |
| `BaseAvatar` | 头像 / Logo：空值或加载失败回退默认图（user/team/contest）；团队 / 比赛 Logo 固定浅色底 `#f4f4f5`、固定描边 `#e4e4e7`，不随主题改色。站点品牌 `BrandMark` 同样固定浅色底，禁止使用 `dark:invert` 等主题反色 |
| `LineList` | 自由插槽无框横线列表壳：表头 / 分隔线 / 骨架 / `.list-empty` 空态 / 可选分页，支持 `#item` |
| `ColumnLineList` + `table-types.ts` | 列驱动 shadcn 表格（由 `AppTableColumn` 生成表头 / 行 / 勾选） |
| `PaginatedTable` | `ColumnLineList` + 分页开关 |
| `PaginatedCardGrid` + `EntityCard` | 卡片列表壳（响应式网格 / 骨架 / 空态 / 分页）与整卡可点击外壳 |
| `Pager` | 分页条（页码窗口 + 总数 + 可选每页条数）；默认按视口收缩，分栏编排候选列表按控件实际可用宽度收缩 |
| `EmptyState` / `ErrorState` | 空态 / 加载失败态（可带重试） |
| `InlineNotice` | 语义提示条（info / success / warning / danger / neutral） |
| `DateTimeField` | 统一 `datetime-local` 输入（时间戳模型 + 清空） |
| `SearchFilterBar` | 搜索框 + 筛选插槽 + 「查询」+ 右侧动作区 |
| `FollowButton` / `SocialUserRow` / `FollowUserList` | 用户社交：关注 / 回关按钮、统一用户行、关注与粉丝分页列表 |
| `RefreshButton` / `FilterCheckbox` | 刷新按钮 / 列表工具条勾选筛选 |
| `WorkbenchShell` / `PageShell` | 视口锁定列表壳 / 自然滚动内容壳 |
| `StatusTag` / `ToneBadge` | 提交状态 / 通用语义徽标（取自 `tone.ts`） |
| `MarkdownView` / `MarkdownEditor` | Markdown 渲染 / 编辑 |
| `CodeEditor` / `SplitPane` | CodeMirror 6 编辑器（异步壳）/ 可拖拽双栏 |
| `EmailCodeInput` / `UserEmailPicker` | 邮箱验证码输入 / 邮箱精确查询选人 |
| `components/problem/*` | 题目元信息、题面、样例、工作台、提交历史、标签选择、测试点导入、SPJ 编辑 |
| `components/submission/SubmissionResult.vue` | 评测结果页统一展示（统计 / 提交人 / 代码 / 测试点） |
| `components/problemsets/ProblemPicker.vue` | 题库选择弹窗 |
| `components/contests/*`、`components/teams/*` | 比赛 / 团队领域组件 |
| `components/community/CommentThread.vue`、`ReportDialog.vue` | 评论与举报 |
| `components/auth/*` | 登录 / 注册壳：左栏波浪面板 + 信号点阵 + 像素点阵字标（Canvas，取 `--brand` / `--foreground` / `--sidebar`，`prefers-reduced-motion` 降级为静态帧；<1280px 收起左栏只留表单） |
| `layout/*` | 应用壳、侧栏、顶栏、命令面板、面包屑、语言 / 主题 / 用户菜单 |

## 9. 代码组织

```text
src/frontend-next/
  eslint.config.js       # ESLint flat config（Vue + TS）
  .prettierrc.json       # Prettier（格式化唯一权威）
  vite.config.ts         # Vite + Vitest
  src/
    api/                 # 统一 HTTP 与领域 API
    assets/              # 设计令牌、默认头像
    components/
      common/ ui/        # 通用展示 / 工作台组件；shadcn-vue 原子组件
      problem/ submission/ problemsets/ contests/ teams/  # 领域组件
    composables/         # 分页 / 防抖草稿 / 自测 / 轮询
    constants/ editor/ i18n/ layout/ router/ stores/ types/ utils/
    views/               # 路由页面（按领域分目录；大页拆 components/ 子组件）
```

- 页面组件管理请求、筛选、弹窗、本页状态；展示组件用 props / emits / 插槽
- 单文件目标 <350 行；大详情页按任务拆 Tabs 子组件，禁止复制粘贴整段模板
- 通过 `api/` 调用后端，统一处理 `{ code, message, data }` 信封
- 样式优先 Tailwind 原子类 + 设计令牌；组件内复杂样式才写 scoped CSS
- 不在组件中硬编码环境 URL、密钥、Token 或权限绕过逻辑

## 10. 工具链与验收

| 工具 | 命令 | 说明 |
| --- | --- | --- |
| ESLint | `npm run lint:check` / `npm run lint` | 静态检查 / 自动修复 |
| Prettier | `npm run format` | 一键格式化 |
| Vitest | `npm test` | 单元测试（jsdom；含 i18n 静态 key 完整性） |
| 类型检查 + 构建 | `npm run build` | `vue-tsc -b` + `vite build` |
| 滚榜大屏冒烟 | `npm run check:scrollboard` | jsdom 逐阶段推进滚榜页，校验起点 `base_rows` + 终局 `final_rows` 一致（加 `--fixture=<json>` 可吃后端真实数据包） |

每次前端变更至少完成：

1. `npm run lint:check`（+ `npm run format`）
2. `npm run build`（类型检查 + 构建）
3. `npm test`
4. 涉及界面时：中英文 + 亮暗主题 + 窄屏 + loading/error/empty 检查
5. 涉及路由时：验证侧栏激活、子跳转、标题、权限过滤、上下文不外跳
6. 涉及 i18n 时：确认无硬编码文案（`keys.spec.ts` 必须通过）
7. 涉及滚榜大屏时：`npm run check:scrollboard`，并最好带一份 `python src/backend/scripts/gen_scrollboard_fixture.py --out /tmp/sb.json` 的真实夹具一起跑

> 模板内联事件禁止多条语句（Prettier 折行会生成非法表达式），多语句逻辑写方法。`@typescript-eslint/no-explicit-any` 暂关闭。

### 提交记录的时间边界

正式比赛和作业详情的 `submissions_scope` 是界面展示范围的依据，服务端始终独立授权每次读取。客户端以 `server_now` 加单调时钟的流逝量估算边界，只用来触发详情刷新，不直接扩大范围。范围变更时作废旧请求并清空旧列表；遇到 403 先重查详情，再按当前范围最多重试一次。
虚拟赛根据当前页签请求排名或个人提交记录，空列表也是合法的虚拟数据，不切换到正式比赛接口。待评测状态由轻量的 `pending` 字段驱动。
