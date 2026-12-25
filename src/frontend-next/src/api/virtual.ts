import { apiRequest } from './http'
import { buildQuery } from '@/utils/query'
import type {
  Board,
  BoardRow,
  ContestDetail,
  ContestRuleType,
  ContestStatusType,
  ContestSubmissionItem,
  PageResult,
  ProblemDetail,
  Submission,
} from '@/types'

export interface Attempt {
  locked?: boolean
  id: string
  contest_id: string
  title: string
  logo?: string | null
  team_id: string | null
  start_time: string
  end_time: string
  finished_at: string | null
  status: ContestStatusType
  running: boolean
}

export interface VirtualHistoryItem extends Attempt {
  registered_count: number | null
}

export interface AdminVirtualSummary extends Attempt {
  creator_id: string
  creator_nickname: string
  team_name: string | null
  rule_type: ContestRuleType
  participant_count: number
  submission_count: number
}

export interface AdminVirtualDetail extends AdminVirtualSummary {
  participants: { user_id: string; nickname: string; joined_at: string }[]
  problems: ContestDetail['problems']
  board: Board
}

export function adminVirtualSessions(query: {
  page: number
  page_size: number
  keyword?: string
  status?: ContestStatusType
  contest_type?: 'public' | 'team'
}) {
  return apiRequest<PageResult<AdminVirtualSummary>>(
    'GET',
    '/admin/virtual-sessions' + buildQuery(query),
  )
}

export function adminVirtualDetail(id: string) {
  return apiRequest<AdminVirtualDetail>('GET', `/admin/virtual-sessions/${id}`)
}

export function adminVirtualSubmissions(
  id: string,
  query: {
    page?: number
    page_size?: number
    keyword?: string
    language?: string
    problem_id?: string
    status?: string
  } = {},
) {
  return apiRequest<PageResult<ContestSubmissionItem>>(
    'GET',
    `/admin/virtual-sessions/${id}/submissions${buildQuery(query)}`,
  )
}

export type VirtualBoard = 'room' | 'history'

export interface VirtualState {
  session: Attempt
  detail: ContestDetail
  now: string
  joined: boolean
  frozen: boolean
  board_mode: VirtualBoard
  me: BoardRow | null
  rows: BoardRow[]
  records: ContestSubmissionItem[]
  pending?: boolean
}

/** Share only the session, never a private profile path, editor or result URL. */
export function virtualLocation(session: Pick<Attempt, 'team_id' | 'contest_id' | 'id'>) {
  const prefix = session.team_id ? '/teams/' + session.team_id : ''
  return { path: prefix + '/contests/' + session.contest_id, query: { virtual: session.id } }
}

export function virtualHistory(query: { page: number; size: number; keyword: string }) {
  return apiRequest<PageResult<VirtualHistoryItem>>('GET', '/contests/me/virtual-sessions' + buildQuery(query))
}

export function virtualApi(cid: string, sid = '') {
  const root = '/contests/' + cid + '/virtual-sessions'
  const path = root + '/' + encodeURIComponent(sid)
  return {
    preview: () => apiRequest<{ active: string | null; solved: number }>('GET', root),
    start: (startTime?: number) =>
      apiRequest<Attempt>(
        'POST',
        root,
        startTime == null ? {} : { start_time: new Date(startTime).toISOString() },
      ),
    state: (board?: VirtualBoard, options?: { includeBoard: boolean; includeRecords: boolean }) =>
      apiRequest<VirtualState>(
        'GET',
        path +
          buildQuery({
            board,
            include_board: options?.includeBoard === false ? 'false' : undefined,
            include_records: options?.includeRecords === false ? 'false' : undefined,
          }),
      ),
    join: () => apiRequest<Attempt>('POST', path + '/join'),
    problem: (id: string) =>
      apiRequest<ProblemDetail>('GET', path + '/problems/' + encodeURIComponent(id)),
    run: (id: string, body: Pick<import('@/types').SelfTestPayload, 'language' | 'code' | 'input'>) =>
      apiRequest<import('@/types').SelfTestResult>('POST', path + '/problems/' + id + '/run-code', body),
    submit: (id: string, body: { language: string; code: string }) =>
      apiRequest<{ submission_id: string; status: string }>(
        'POST',
        path + '/problems/' + id + '/submissions',
        body,
      ),
    result: (id: string) =>
      apiRequest<Submission>('GET', path + '/submissions/' + encodeURIComponent(id)),
  }
}

export function duration(ms: number) {
  const seconds = Math.max(0, Math.floor(ms / 1000))
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map((n) => String(n).padStart(2, '0'))
    .join(':')
}
