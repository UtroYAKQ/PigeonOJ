import { request } from './http'
import type { ProblemLanguage } from '@/types'

export type DraftContext =
  | { context: 'problems' | 'personal' }
  | { context: 'orgs'; org_id: string }
  | { context: 'teams'; team_id: string }
  | { context: 'problem-sets'; set_id: string }
  | { context: 'team-sets'; team_id: string; set_id: string }
  | { context: 'contests'; contest_id: string }
  | { context: 'team-contests'; team_id: string; contest_id: string }
  | { context: 'homework'; team_id: string; homework_id: string }
  | { context: 'verify' }
  | { context: 'verify-invite'; inviteToken: string }

export interface CloudDraft { code: string; updated_at: string }

export function codeDraftRequest(
  problemId: string,
  language: ProblemLanguage,
  context: DraftContext,
  token: string,
  code?: string,
  ifAbsent = false,
): Promise<CloudDraft | null> {
  const params = new URLSearchParams()
  const headers: Record<string, string> = { Authorization: 'Bearer ' + token }
  if (ifAbsent) headers['X-Draft-If-Absent'] = 'true'
  for (const [key, value] of Object.entries(context)) {
    if (key === 'inviteToken') headers['X-Verification-Invite'] = value
    else if (value !== undefined) params.set(key, value)
  }
  return request<CloudDraft | null>(
    `/users/me/code-drafts/${encodeURIComponent(problemId)}/${encodeURIComponent(language)}?${params}`,
    { headers, timeout: 15000, ...(code === undefined ? {} : { method: 'PUT', body: { code } }) },
  )
}
