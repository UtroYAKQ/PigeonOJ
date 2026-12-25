import { apiRequest } from './http'
import { buildQuery } from '@/utils/query'
import type {
  PageResult,
  ProblemDetail,
  SelfTestResult,
  Submission,
  SubmissionStatus,
} from '@/types'

interface HomeworkFields {
  title: string
  instructions: string
  starts_at: string | null
  due_at: string
  allow_late: boolean
  show_editorial: boolean
}
export type HomeworkForm = HomeworkFields &
  ({ org_set_id: string; problem_ids?: never } | { problem_ids: string[]; org_set_id?: never })
export interface Homework extends HomeworkFields {
  id: string
  set_id: string | null
  starts_at: string
}
export interface HomeworkProblem {
  id: string
  title: string
}
export interface Progress {
  user_id: string
  nickname: string
  solved: string[]
  scores: Record<string, number>
  late: boolean
}
export interface HomeworkStanding extends Progress {
  rank: number
}
export interface HomeworkDetail extends Homework {
  can_manage: boolean
  /** Current submission permission as evaluated by the server. */
  submissions_scope: import('@/utils/submissionScope').SubmissionScope
  /** Server time when this permission snapshot was evaluated. */
  server_now?: string
  can_submit: boolean
  problems: HomeworkProblem[]
  members: Progress[]
  member_count: number | null
}
export interface HomeworkAttempt {
  id: string
  user_id: string
  nickname: string
  problem_id: string
  status: SubmissionStatus
  score: number
  time_used_ms: number | null
  memory_used_kb: number | null
  language: string
  is_late: boolean
  created_at: string
}
export interface HomeworkAttemptQuery {
  page: number
  page_size?: number
  problem_id?: string
  language?: string
  status?: string
  keyword?: string
}

export function homeworkScore(row: Pick<Progress, 'scores'>): number {
  return Object.values(row.scores).reduce((total, score) => total + score, 0)
}

export function homeworkApi(teamId: string, taskId = '') {
  const root = `/teams/${teamId}/homeworks`
  const task = `${root}/${taskId}`
  return {
    list: (query: { page: number; page_size?: number; keyword?: string }) =>
      apiRequest<PageResult<Homework>>('GET', `${root}${buildQuery(query)}`),
    create: (body: HomeworkForm) => apiRequest<Homework>('POST', root, body),
    detail: () => apiRequest<HomeworkDetail>('GET', task),
    members: (query: { page: number; page_size: number; keyword?: string }) =>
      apiRequest<PageResult<HomeworkStanding>>('GET', `${task}/members${buildQuery(query)}`),
    problem: (pid: string) => apiRequest<ProblemDetail>('GET', `${task}/problems/${pid}`),
    run: (pid: string, body: { language: string; code: string; input?: string }) =>
      apiRequest<SelfTestResult>('POST', `${task}/problems/${pid}/run-code`, body),
    submit: (pid: string, body: { language: string; code: string }) =>
      apiRequest<{ submission_id: string }>('POST', `${task}/problems/${pid}/submissions`, body),
    attempts: (uid: string, query: HomeworkAttemptQuery) =>
      apiRequest<PageResult<HomeworkAttempt>>(
        'GET',
        `${task}/members/${uid}/submissions${buildQuery(query)}`,
      ),
    submissions: (query: HomeworkAttemptQuery) =>
      apiRequest<PageResult<HomeworkAttempt>>('GET', `${task}/submissions${buildQuery(query)}`),
    submission: (sid: string) => apiRequest<Submission>('GET', `${task}/submissions/${sid}`),
  }
}
