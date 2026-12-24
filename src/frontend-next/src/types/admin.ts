/**
 * 管理 / 运维模块类型（docs/contracts.md §12）。
 */

import type { SubmissionContextType } from './judge'

/** 在线用户面板条目（每活跃会话一行，docs/contracts.md §12） */
export interface OnlineUser {
  user_id: string
  nickname: string
  email: string
  avatar_url: string | null
  role: string | null
  status: string
  device_info: string | null
  ip_address: string | null
  location: string | null
  last_active_at: string
  session_created_at: string
}

/** 全站提交面板条目（admin，docs/contracts.md §12） */
export interface AdminSubmission {
  id: string
  problem_id: string
  problem_title: string | null
  contest_title: string | null
  rule_type: 'ACM' | 'IOI' | null
  contest_phase: 'pre' | 'official' | 'post' | 'virtual' | null
  homework_title: string | null
  is_late: boolean
  /** 提交入口，沿用历史字段名 */
  problem_scope: SubmissionContextType
  team_name: string | null
  org_name: string | null
  user_id: string
  nickname: string
  language: string
  submit_type: 'practice' | 'contest' | 'verify' | 'homework'
  status: string
  score: number
  time_used_ms: number | null
  memory_used_kb: number | null
  created_at: string
}

// ---------------- 系统配置 ----------------

export type ConfigCategory =
  'site' | 'auth_email' | 'team' | 'contest' | 'model' | 'token' | 'sandbox' | 'log' | 'community'

export interface SystemConfigItem {
  id: string
  category: ConfigCategory
  config_key: string
  config_value: unknown
  description: string | null
  updated_by: string | null
  updated_at: string
}

// ---------------- 日志 ----------------

export type LogType = 'request' | 'login' | 'exception'

export interface RequestLogRow {
  id: string
  request_id: string
  user_id: string | null
  /** 用户昵称（后端批量 JOIN 回填） */
  nickname: string | null
  method: string
  path: string
  status_code: number
  ip_address: string | null
  /** ip2region 离线解析：「中国 浙江省 杭州市 阿里云」；内网「内网IP」；null=解析失败 */
  location: string | null
  user_agent: string | null
  /** extra.device：{browser, os, device}，由后端 UA 解析生成 */
  device: { browser: string | null; os: string | null; device: string | null } | null
  duration_ms: number | null
  created_at: string
}

export interface LoginLogRow {
  id: string
  user_id: string | null
  nickname: string | null
  email: string | null
  action: string
  ip_address: string | null
  location: string | null
  user_agent: string | null
  success: boolean
  reason: string | null
  created_at: string
}

export interface ExceptionLogRow {
  id: string
  level: 'error' | 'warning' | 'fatal'
  message: string
  traceback: string | null
  request_id: string | null
  user_id: string | null
  created_at: string
}

export interface LogQuery {
  page?: number
  page_size?: number
  keyword?: string
  /** 昵称模糊过滤（关联 users.nickname） */
  nickname?: string
  start?: string
  end?: string
}

// ---------------- 沙箱状态 ----------------

export type SandboxNodeStatus = 'online' | 'offline'

export interface SandboxNode {
  id: string
  name: string
  status: SandboxNodeStatus
  /** 0~1 负载 */
  load: number
  cpu_usage: number
  memory_usage: number
  running_tasks: number
  last_heartbeat_at: string
  version: string
}

// ---------------- 用户管理查询 ----------------

export interface AdminUserQuery {
  page?: number
  page_size?: number
  keyword?: string
  status?: string
}

// ---------------- 举报 ----------------

export type ReportStatus = 'pending' | 'handled' | 'ignored'
export type ReportType = 'problem' | 'solution' | 'plaza_post' | 'post' | 'comment' | 'user'

export interface Report {
  id: string
  target_type: ReportType
  target_id: string
  /** 目标内容摘要（内容表实现后回填；当前可能为 null） */
  target_summary: string | null
  reporter_id: string
  reporter_nickname: string
  reason: string
  status: ReportStatus
  handled_by: string | null
  handled_at: string | null
  created_at: string
}
// ---------------- 服务器状态 ----------------

export type SystemDependencyStatus = 'up' | 'down'

export interface SystemDependency {
  status: SystemDependencyStatus
  latency_ms: number | null
}

export interface SystemServerMetrics {
  cpu_percent: number | null
  memory_used_bytes: number | null
  memory_total_bytes: number | null
  memory_percent: number | null
  load_1: number | null
  load_5: number | null
  load_15: number | null
}

export interface SystemProcessMetrics {
  pid: number
  version: string
  uptime_seconds: number
  container_cpu_percent: number | null
  container_memory_bytes: number | null
  container_memory_limit_bytes: number | null
  rss_bytes: number | null
  threads: number | null
  db_checked_out: number | null
  db_capacity: number | null
}

export interface SystemServicesMetrics {
  database: SystemDependency
  redis: SystemDependency
  storage: SystemDependency
}

export interface SystemJudgeMetrics {
  nodes_online: number
  capacity: number
  running_tasks: number
  free_slots: number
  pending: number
  judging: number
  oldest_pending_seconds: number | null

}

export interface SystemRequestMetrics {
  window_seconds: number
  total: number
  server_errors: number
  avg_ms: number | null
  p95_ms: number | null
  p99_ms: number | null
}

export interface SystemStatusMeta {
  sampled_at: string | null
  sampler_ok: boolean
  environment: string
  app_version: string
  degraded_sources: string[]
}

export interface SystemStatus {
  server: SystemServerMetrics
  process: SystemProcessMetrics
  services: SystemServicesMetrics
  judge: SystemJudgeMetrics
  requests: SystemRequestMetrics
  meta: SystemStatusMeta
}
