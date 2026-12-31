/**
 * 题单模块类型（docs/contracts.md §8）。
 * 团队题单恒 team_visible（全队可见；admin_visible 分支随组织化改造移除）。
 */
import type { SubmissionStatus } from './judge'

/** 题单可见性：全站 public/private；团队 team_visible；组织 org_visible */
export type ProblemSetVisibilityType = 'public' | 'private' | 'team_visible' | 'org_visible'

/** 题单内题目项（题目元信息随行返回） */
export interface ProblemSetItem {
  problem_id: string
  title: string
  /** 题目归属组织（NULL=全站题；详情跳转用） */
  org_id?: string | null
  difficulty?: number | null
  /** 题目限制（与题库列表口径一致） */
  time_limit_ms?: number
  memory_limit_mb?: number
  /** 当前用户作答状态（登录请求回填）：true=已通过 / false=已尝试未通过 / null|缺省=未提交过（未登录恒缺省） */
  solved?: boolean | null
  /** 本团队练习提交/AC 次数；非团队或无权查看统计时缺省或 null。 */
  submission_count?: number | null
  accepted_count?: number | null
  /** 历史题目不可作答，但保留排序、进度；can_open 独立表达当前题面访问权。 */
  unavailable?: boolean
  can_open?: boolean
  sort_order: number
}

export interface ProblemSetSummary {
  id: string
  title: string
  description?: string | null
  visibility: ProblemSetVisibilityType
  status: 'active' | 'archived'
  owner_id: string
  /** 归属团队（非空 = 团队题单；题单中心 / mine 恒为空，管理视图区分来源用） */
  team_id?: string | null
  /** 归属组织（非空 = 组织预设题单） */
  org_id?: string | null
  /** 团队题单导入来源（复制快照溯源） */
  source_org_id?: string | null
  source_set_id?: string | null
  /** 来源组织名（列表 / 详情展示） */
  source_org_name?: string | null
  item_count: number
  created_at: string
  updated_at: string
}

/** 题单详情：题目按 sort_order 展示（刷题不强制按序完成） */
export interface ProblemSetDetail extends ProblemSetSummary {
  items: ProblemSetItem[]
  /** 题单内全部题目 id（分页时仍返回全量，供编排候选去重 / 前端判断已选） */
  item_ids: string[]
  /** 分页统计：题单内题目总数 / 当前用户已解数 */
  items_total: number
  solved_count: number
  page: number
  page_size: number
  can_manage: boolean
  /** 创建人昵称（详情页展示；列表不携带） */
  owner_name: string
}

/** 编排题目：按页整页批量提交（统一保存：删除 / 本页重排 / 末尾追加） */
export interface ProblemSetItemsArrangePayload {
  page: number
  page_size: number
  /** 本页内移除的题目 */
  removed_problem_ids: string[]
  /** 追加到题单末尾的新题 */
  appended_problem_ids: string[]
  /** 本页保留题目的最终顺序（不含新增 / 已移除） */
  ordered_problem_ids: string[]
}

export interface ProblemSetCreatePayload {
  title: string
  description?: string | null
  visibility?: 'public' | 'private'
}

/** 编辑题单元信息（缺省不动，传即改） */
export interface ProblemSetEditPayload {
  title?: string
  description?: string | null
  visibility?: 'public' | 'private'
}

/** 编排题目：全量替换题单内列表；同题单内 problem_id 不得重复 */
export interface ProblemSetItemsPayload {
  items: Array<{ problem_id: string; sort_order: number }>
}

export interface ProblemSetListQuery {
  page?: number
  page_size?: number
  keyword?: string
  /** 题单中心「我的」勾选：仅本人未下线题单（含私有；须登录） */
  mine?: boolean
}

/** 管理视图查询（来源筛选：solo=全站题单 / team=团队题单 / org=组织题单） */
export interface AdminProblemSetListQuery extends ProblemSetListQuery {
  status?: 'active' | 'archived'
  ownership?: 'solo' | 'team' | 'org'
}

/** 组织预设题单列表查询 */
export interface OrgProblemSetListQuery {
  page?: number
  page_size?: number
  keyword?: string
  status?: 'active' | 'archived'
}

/** 创建组织预设题单（可见性恒 org_visible，无可见性入参） */
export interface OrgProblemSetCreatePayload {
  title: string
  description?: string | null
}

/** 团队从组织题单一键导入（来源组织 + 来源题单） */
export interface TeamProblemSetImportPayload {
  org_id: string
  set_id: string
}

/** 团队题单排行榜列：题单内单个题目（列头按 order 递增 1..N） */
export interface TeamSetBoardProblem {
  problem_id: string
  title: string
  order: number
}

/** 团队题单排行榜单元格（按 problems 顺序对齐的分数数组，不用每格重复 problem_id） */
export interface TeamSetBoardMember {
  rank: number
  user_id: string
  nickname: string
  total_score: number
  scores: Array<number | null>
}

export interface TeamSetBoard {
  set_id: string
  team_id: string
  problem_count: number
  problems: TeamSetBoardProblem[]
  rows: TeamSetBoardMember[]
  total: number
  page: number
  page_size: number
}

/** 团队题单提交记录行（仅团队管理者可见） */
export interface TeamSetSubmissionItem {
  id: string
  user_id: string
  nickname: string
  avatar_url?: string | null
  problem_id: string
  problem_title: string
  problem_order?: number | null
  language: string
  status: SubmissionStatus
  score: number
  time_used_ms?: number | null
  memory_used_kb?: number | null
  created_at: string
}

export interface TeamSetSubmissionQuery {
  page?: number
  page_size?: number
  keyword?: string
  language?: string
  status?: string
  problem_id?: string
}
