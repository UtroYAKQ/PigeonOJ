/**
 * 比赛模块类型（docs/contracts.md §9）。
 * 团队比赛（contest_type='team'）随 teams 模块开放，我的比赛列表会返回并携带 team_id。
 */
import type { SubmissionStatus } from './judge'

export type ContestRuleType = 'ACM' | 'IOI'
export type ContestVisibility = 'listed' | 'unlisted'
export type ContestStatusType = 'scheduled' | 'running' | 'finished'
export type RegistrationStatusType = 'registered' | 'cancelled'

/** 比赛题目编排项（letter 自动分配；score 为 IOI 单题分值） */
export interface ContestProblemPayload {
  problem_id: string
  score?: number
}

export interface ContestCreatePayload {
  title: string
  identifier_prompt?: string | null
  description?: string | null
  /** 比赛头像 URL（/files/upload/image 上传后的公开地址） */
  logo?: string | null
  rule_type: ContestRuleType
  visibility?: ContestVisibility
  start_time: string
  end_time: string
  register_start_time: string
  register_end_time: string
  /** 封榜时间（绝对时刻；缺省 = 不封榜） */
  freeze_time?: string | null
  problems?: ContestProblemPayload[]
}

/** 编辑比赛（缺省不动；problems 传即全量重排；freeze_time 显式 null = 取消封榜） */
export interface ContestEditPayload {
  title?: string
  identifier_prompt?: string | null
  description?: string | null
  logo?: string | null
  rule_type?: ContestRuleType
  visibility?: ContestVisibility
  start_time?: string
  end_time?: string
  register_start_time?: string
  register_end_time?: string
  freeze_time?: string | null
  problems?: ContestProblemPayload[] | null
}

export interface ContestProblemItem {
  problem_id: string
  letter?: string | null
  score: number
  sort_order: number
  title: string
  difficulty?: number | null
  /** 本人在该比赛内的作答状态：true=已通过 / false=已尝试未通过 / null=未提交过（匿名恒 null） */
  solved?: boolean | null
  /** 本场通过人数（去重用户；排除赛后补题；封榜期按封榜边界截断） */
  accepted_count?: number
  /** 本场提交数（排除赛后补题） */
  submission_count?: number
}

export interface ContestSummary {
  id: string
  title: string
  description?: string | null
  logo?: string | null
  contest_type: 'public' | 'team'
  visibility?: ContestVisibility
  rule_type: ContestRuleType
  start_time: string
  end_time: string
  register_start_time: string
  register_end_time: string
  /** 封榜时间（绝对时刻；null = 不封榜） */
  freeze_time: string | null
  board_frozen: boolean
  status: ContestStatusType
  problem_count: number
  registered_count: number
  created_at: string
  updated_at: string
}

/** 比赛详情：报名状态与时间窗口能力位；题目仅在看题窗口内携带 */
export interface ContestDetail extends ContestSummary {
  my_registration?: RegistrationStatusType | null
  identifier_prompt?: string | null
  my_participant_identifier?: string | null
  can_register: boolean
  can_view_problems: boolean
  can_test?: boolean
  can_submit: boolean
  can_manage: boolean
  invite_link_active?: boolean
  /** Current submission permission as evaluated by the server. */
  submissions_scope?: 'own' | 'all' | 'denied'
  /** Server time when this permission snapshot was evaluated. */
  server_now?: string
  /** 比赛公告（Markdown，赛时可改；空 = 未发布） */
  announcement?: string | null
  announcement_updated_at?: string | null
  problems: ContestProblemItem[]
}

/** 榜单单题格子（is_frozen=true 表示封榜快照；problem_score 为该题满分，用于分母） */
export interface BoardCell {
  problem_id: string
  letter?: string | null
  problem_score: number
  accepted: boolean
  attempts: number
  penalty: number
  score: number
  is_frozen: boolean
  accepted_at?: string | null
}

export interface BoardRow {
  rank: number
  user_id: string
  nickname: string
  participant_identifier?: string | null
  solved: number
  total_penalty: number
  total_score: number
  cells: BoardCell[]
}

export interface Board {
  contest_id: string
  rule_type: ContestRuleType
  board_frozen: boolean
  rows: BoardRow[]
  /** 当前登录用户自己的榜单行（封榜后与共享榜单同源快照；未参赛为 null） */
  me: BoardRow | null
}

/** 滚榜单步：揭晓一条封榜期提交（队伍行随之重排动画） */
export interface RevealStep {
  user_id: string
  nickname: string
  problem_id: string
  letter?: string | null
  submission_id: string
  created_at: string
  accepted: boolean
  /** IOI：该步后该格分数（ACM 恒 0） */
  score: number
  /** ACM：该步后该格罚时（分钟） */
  penalty: number
  attempts: number
}

/** 滚榜数据包（赛后大屏工具，管理角色专用；只读不解冻） */
export interface ScoreboardShow {
  contest_id: string
  title: string
  rule_type: ContestRuleType
  board_frozen: boolean
  frozen_at?: string | null
  problems: ContestProblemItem[]
  base_rows: BoardRow[]
  final_rows: BoardRow[]
  steps: RevealStep[]
}

export interface MyContestItem extends ContestSummary {
  locked?: boolean
  my_registration: RegistrationStatusType
  /** 团队赛所属团队；个人主页点击时用于回到团队上下文 */
  team_id: string | null
}

/** 比赛提交记录列表项（比赛期间隐藏，赛后开放；行可点开详情） */
export interface ContestSubmissionItem {
  contest_phase?: 'pre' | 'official' | 'post' | 'virtual'
  user_id: string
  id: string
  problem_id: string
  letter?: string | null
  problem_title?: string | null
  language: string
  status: SubmissionStatus
  score: number | null
  time_used_ms: number | null
  memory_used_kb: number | null
  /** 赛制快照：ACM 二值分不展示为 IOI 分数 */
  rule_type: ContestRuleType
  nickname: string
  created_at: string
}

export interface ContestListQuery {
  page?: number
  page_size?: number
  status?: ContestStatusType
  /** 名称关键字（模糊匹配） */
  keyword?: string
  /** 类型过滤（管理视图）：public=公开赛 / team=团队赛；缺省 = 全量 */
  contest_type?: 'public' | 'team'
}
