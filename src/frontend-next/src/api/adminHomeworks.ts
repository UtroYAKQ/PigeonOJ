import { apiRequest, downloadBinary } from './http'
import type { PageResult } from '@/types'
import { buildQuery } from '@/utils/query'

export type HomeworkStatus = 'upcoming' | 'active' | 'ended'

export interface AdminHomeworkSummary {
  id: string
  title: string
  team_id: string
  team_name: string
  starts_at: string
  due_at: string
  allow_late: boolean
  status: HomeworkStatus
  problem_count: number
  assigned_count: number
  submitted_count: number
  completed_count: number
}

export interface AdminHomeworkDetail extends AdminHomeworkSummary {
  instructions: string
}

export interface AdminHomeworkProgress {
  user_id: string
  nickname: string
  submitted_problems: number
  solved_problems: number
  submission_count: number
  late: boolean
  last_submitted_at: string | null
}

export function adminListHomeworks(query: {
  page: number
  page_size: number
  team_id?: string
  keyword?: string
  status?: HomeworkStatus
}) {
  return apiRequest<PageResult<AdminHomeworkSummary>>('GET', `/admin/homeworks${buildQuery(query)}`)
}

export function adminGetHomework(id: string) {
  return apiRequest<AdminHomeworkDetail>('GET', `/admin/homeworks/${id}`)
}

export function adminGetHomeworkProgress(id: string, query: { page: number; page_size: number }) {
  return apiRequest<PageResult<AdminHomeworkProgress>>(
    'GET', `/admin/homeworks/${id}/progress${buildQuery(query)}`,
  )
}

export function adminExportHomeworkProgress(id: string, lang: 'zh' | 'en') {
  return downloadBinary(
    `/admin/homeworks/${id}/progress.csv${buildQuery({ lang })}`,
    `homework-${id}-progress.csv`,
  )
}
