/**
 * 题库模块类型（docs/contracts.md §7）。
 */

export type LanguageScope = 'default' | 'sql' | ProblemLanguage[]
export type ProblemLanguage = 'python3.12' | 'cpp17' | 'java21' | 'sqlite' | 'php8.3'

/** 标签（GET /problems/tags 公开激活列表；/admin/tags 管理全量） */
export interface ProblemTagItem {
  id: string
  name: string
  color?: string | null
  status?: 'active' | 'archived'
  created_at?: string
}

export interface ProblemSummary {
  id: string
  title: string
  time_limit_ms: number
  memory_limit_mb: number
  status: string
  visibility?: string
  is_verified?: boolean
  /** scope=mine 管理视图返回：未验题或案例晚于最近验题通过时间变更 */
  needs_reverification?: boolean
  created_at?: string
  /** 难度分（手动填写，类似 Codeforces；null/缺省 = 未评分） */
  difficulty?: number | null
  /** 通过率统计计数（problem_counters；排除 verify / system_error） */
  submission_count?: number
  accepted_count?: number
  /** 当前用户作答状态（登录请求回填）：true=已通过 / false=已尝试未通过 / null|缺省=未提交过（未登录恒缺省） */
  solved?: boolean | null
  /** 标签列表（含 id/name/color，用于渲染彩色标签） */
  tags?: ProblemTagItem[]
}

export type BookmarkItem =
  | (ProblemSummary & { locked: false })
  | (Pick<ProblemSummary, 'id' | 'title'> & { locked: true })

export interface ProblemSample {
  name: string
  input: string
  output: string | null
  /** 样例解释（Markdown；空字符串 = 无解释，不渲染解释区块） */
  explanation?: string
}
export interface ProblemTestCase {
  id: string
  name: string | null
  sort_order: number
  input: string | null
  expected_output: string | null
  /** true = 当前为暂存目标状态（改动未验题晋升） */
  staged?: boolean
}

/** 题目详情（不含测试点——测试点走独立管理端点 GET /problems/:id/test-cases） */
export interface ProblemDetail extends ProblemSummary {
  allowed_languages?: LanguageScope
  pending_languages?: LanguageScope | null
  has_sqlite_standard?: boolean
  practice_team_id?: string | null
  /** 题目背景（必填；存量数据为「无」） */
  background: string
  description: string
  input_description?: string | null
  output_description?: string | null
  /** 题面说明（可选，Markdown，渲染于题面最后） */
  note?: string | null
  /** 官方题解：仅题目的管理者（admin 或创建者）返回 */
  solution?: string | null
  owner_id: string
  samples: ProblemSample[]
  tags: ProblemTagItem[]
  can_manage: boolean
  /** 官方题解入口是否开放（比赛进行中后端收紧为 false） */
  can_view_editorial?: boolean
  verified_at?: string | null
  published_at?: string | null
  /** 发布门禁：未验题 / 测试点或样例晚于最近验题通过时间变更须重验 */
  needs_reverification?: boolean
  /** 测试点集合状态缓存：empty / to_verify / to_reverify / ok */
  case_status?: string | null
  samples_updated_at?: string | null
  /** SPJ 特判题（生效集特判程序非空，docs/contracts.md §10.6） */
  has_spj?: boolean
}

// 题面与工作台也用于邀请链接；邀请响应不包含发布状态或统计数据。
export type ProblemMetadata = Pick<ProblemDetail, 'title' | 'time_limit_ms' | 'memory_limit_mb'> &
  Partial<Pick<ProblemDetail, 'status' | 'visibility' | 'needs_reverification' | 'tags' | 'difficulty' | 'submission_count' | 'accepted_count'>>

export type ProblemWorkbenchProblem = ProblemMetadata &
  Pick<ProblemDetail, 'id' | 'background' | 'description' | 'input_description' | 'output_description' | 'samples' | 'note' | 'solution' | 'allowed_languages'>

/** 特判程序目标状态（GET /problems/:id/spj；暂存优先，code=null 表示目标状态无特判程序） */
export interface ProblemSpj {
  code: string | null
  /** true = 当前为暂存目标状态（改动未验题晋升） */
  staged: boolean
}

export type ProblemPackageFormat = 'fps' | 'polygon' | 'icpc'
export type ProblemImportFormat = 'auto' | 'fps' | 'loj' | 'polygon' | 'icpc'
export type ProblemImportVisibility = 'public' | 'private'
export type KattisPackageVersion = '2025-09' | 'legacy-icpc'

/** 题目包导入单题结果（POST /admin/problems/import；docs/contracts.md §7.8） */
export interface ProblemImportItem {
  title: string
  /** published / draft / draft_spj / duplicate / skipped_spj / unsupported / failed */
  status: string
  problem_id?: string | null
  message?: string | null
  warnings?: string[]
}

/** 题目包导入汇总（FPS / Polygon / Kattis-ICPC） */
export interface ProblemImportResult {
  total_parsed: number
  imported: number
  truncated: boolean
  format?: string
  results: ProblemImportItem[]
}

/** Backward-compatible FPS aliases */
export type FpsImportItem = ProblemImportItem
export type FpsImportResult = ProblemImportResult

/** 测试点列表（独立管理端点 GET /problems/:id/test-cases；仅题目管理者可读） */
export interface ProblemTestCaseList {
  cases: ProblemTestCase[]
  updated_at?: string | null
}

/** 测试点草稿：编辑器内编辑；id 存在表示服务器已有该测试点（保存时按行 diff 增量提交） */
export interface TestCaseDraft {
  id?: string
  name: string
  input: string
  expected_output: string | null
  sort_order: number
  /** 暂存目标状态标记（服务器返回；保存后按响应重置） */
  staged?: boolean
}

/**
 * 增量更新测试点载荷（PATCH /problems/:id/test-cases）；id=null 表示新增。
 * input/expected_output 传字符串则整体替换该侧内容（空字符串 = 清空）；
 * 前端编辑器始终提交完整内容，清空的文本框以 "" 提交
 */
export interface TestCaseUpsertPayload {
  has_output?: boolean
  id?: string | null
  name: string
  input: string
  expected_output: string | null
  sort_order: number
}

export interface ProblemListQuery {
  page?: number
  page_size?: number
  keyword?: string
  tag?: string | string[]
  /** mine = 我的题目管理视图（创建者看全部自己的题目；管理角色看可管理范围） */
  scope?: 'all' | 'mine'
  /** 题库中心「我的」勾选：仅本人已发布题目（任意可见性，含私有已发布；须登录） */
  mine?: boolean
  status?: 'draft' | 'published' | 'archived'
  /** 来源过滤（仅 scope=mine 生效）：solo=全站题 / org=组织题 */
  ownership?: 'solo' | 'org'
  /** 难度分闭区间筛选（未评分题目不落入任何区间） */
  difficulty_min?: number
  difficulty_max?: number
}

export interface ProblemEditPayload {
  allowed_languages?: LanguageScope
  title?: string
  background?: string | null
  description?: string
  input_description?: string | null
  output_description?: string | null
  /** 题面说明（Markdown；空字符串 = 清空，undefined = 不改动） */
  note?: string | null
  solution?: string | null
  /** 激活标签名（≤8；全量替换关联，undefined = 不改动） */
  tags?: string[]
  visibility?: string
  time_limit_ms?: number
  memory_limit_mb?: number
  /** 难度分（≥0；undefined = 不改动，沿用后端 ProblemUpdate 约定） */
  difficulty?: number | null
}

export interface ProblemCreatePayload extends ProblemEditPayload {
  title: string
  background: string
  description: string
  /** 题面要素必填（docs/contracts.md §7） */
  input_description: string
  output_description: string
}
