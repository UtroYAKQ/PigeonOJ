import { apiRequest } from './http'
import { buildQuery } from '@/utils/query'
import type {
  BoardRow,
  ContestDetail,
  ContestStatusType,
  ContestSubmissionItem,
  PageResult,
  ProblemDetail,
  Submission,
} from '@/types'

export interface Attempt {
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
  return apiRequest<PageResult<Attempt>>('GET', '/contests/me/virtual-sessions' + buildQuery(query))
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
      apiRequest<VirtualState>('GET', path + buildQuery({
        board,
        include_board: options?.includeBoard === false ? 'false' : undefined,
        include_records: options?.includeRecords === false ? 'false' : undefined,
      })),
    join: () => apiRequest<Attempt>('POST', path + '/join'),
    problem: (id: string) =>
      apiRequest<ProblemDetail>('GET', path + '/problems/' + encodeURIComponent(id)),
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
