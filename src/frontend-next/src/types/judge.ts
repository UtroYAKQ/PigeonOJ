/**
 * 判题 / 提交模块类型（docs/contracts.md §10）。
 */
import type { ProblemLanguage } from './problem'

export type SubmissionStatus =
  | 'pending'
  | 'judging'
  | 'accepted'
  | 'wrong_answer'
  | 'time_limit_exceeded'
  | 'memory_limit_exceeded'
  | 'output_limit_exceeded'
  | 'runtime_error'
  | 'compile_error'
  | 'system_error'

export type SubmissionContextType = 'global' | 'team' | 'org' | 'personal'

export interface Submission {
  id: string
  problem_id?: string
  problem_title?: string | null
  /** 本人历史题目当前无法访问；problem_title 可能是历史快照。 */
  locked?: boolean
  context_type?: SubmissionContextType
  user_id?: string | null
  nickname?: string | null
  language?: string
  contest_phase?: 'pre' | 'official' | 'post' | 'virtual' | null
  is_late?: boolean
  submit_type?: string
  /** 赛制快照：ACM 二值分（AC=满分否则 0）不展示为 IOI 分数 */
  rule_type?: 'ACM' | 'IOI' | null
  code?: string
  status: SubmissionStatus
  /** 赛制计分：ACM 二值（AC=满分否则 0）；IOI / 练习 = 通过测试点比例部分计分 */
  score: number | null
  time_used_ms: number | null
  memory_used_kb: number | null
  error_message?: string | null
  created_at?: string
  cases?: SubmissionCaseResult[]
}

export interface SubmissionCaseResult {
  id: string
  case_name: string | null
  status: string
  time_used_ms: number | null
  memory_used_kb: number | null
  score: number | null
  output: string | null
  /** SPJ 判定信息（特判程序输出，如 "wrong answer expected 3, found 4"；非 SPJ 为 null） */
  message?: string | null
}

export interface SubmissionListQuery {
  page?: number
  page_size?: number
  problem_id?: string
  status?: SubmissionStatus
}

/** 题目管理视角的提交列表项（题目管理角色可见全员提交，含提交人昵称） */
export interface ProblemSubmissionItem {
  can_view_code: boolean
  id: string
  user_id: string
  nickname: string
  language: string
  submit_type: string
  status: SubmissionStatus
  score: number | null
  time_used_ms: number | null
  memory_used_kb: number | null
  created_at: string
}

/** 创建练习提交载荷（POST /submissions）。验题使用专用提交端点。 */
export interface SubmissionCreatePayload {
  problem_id: string
  language: ProblemLanguage
  code: string
}

/** 用户自测载荷（POST /problems/{id}/run-code）：单次运行，无测试点、不计分、不落库 */
export interface SelfTestPayload {
  problem_id: string
  language: ProblemLanguage
  code: string
  /** 自定义 stdin（可空） */
  input?: string
  invite_token?: string
}

/** 用户自测结果：仅程序 stdout 与运行元信息（无比对、无期望输出） */
export interface SelfTestResult {
  status: SubmissionStatus | 'ok'
  output: string
  error_message: string | null
  time_used_ms: number
  memory_used_kb: number | null
}
