import { apiRequest, request } from './http'
import { buildQuery } from '@/utils/query'
import type {
  PageResult,
  SelfTestPayload,
  SelfTestResult,
  Submission,
  SubmissionCreatePayload,
  SubmissionListQuery,
} from '@/types'

export function createSubmission(
  body: SubmissionCreatePayload,
): Promise<{ submission_id: string; status: string }> {
  return apiRequest('POST', '/submissions', body)
}

export function listSubmissions(query: SubmissionListQuery = {}): Promise<PageResult<Submission>> {
  return apiRequest('GET', `/submissions${buildQuery(query)}`)
}
export function getSubmissionStatus(id: string): Promise<Pick<Submission, 'status'>> {
  return apiRequest('GET', `/submissions/${id}/status`)
}

export function getSubmission(id: string, inviteToken?: string): Promise<Submission> {
  if (inviteToken) {
    return request<Submission>(`/submissions/${id}`, {
      headers: { 'X-Verification-Invite': inviteToken },
    })
  }
  return apiRequest('GET', `/submissions/${id}`)
}

/** 用户自测：经判题节点一次性运行，仅回传 stdout（docs/contracts.md §10.8） */
export function runProblemCode(body: SelfTestPayload): Promise<SelfTestResult> {
  return apiRequest('POST', `/problems/${body.problem_id}/run-code`, {
    language: body.language,
    code: body.code,
    input: body.input ?? '',
    ...(body.invite_token ? { invite_token: body.invite_token } : {}),
  })
}

export function submitPersonal(problemId: string, body: Pick<SubmissionCreatePayload, 'language' | 'code'>) {
  return apiRequest<{ submission_id: string }>('POST', `/users/me/problems/${problemId}/submissions`, body)
}

export function runPersonal({ problem_id, language, code, input }: SelfTestPayload) {
  return apiRequest<SelfTestResult>('POST', `/users/me/problems/${problem_id}/run-code`, {
    language, code, input: input ?? '',
  })
}

/** 特定题目的本人验题历史，邀请入口沿用其有效链接。 */
export function listMyVerificationSubmissions(
  problemId: string, query: SubmissionListQuery = {}, inviteToken?: string,
): Promise<PageResult<Submission>> {
  return apiRequest('GET', `/problems/${problemId}/verify/submissions${buildQuery({
    page: query.page, page_size: query.page_size, invite_token: inviteToken,
  })}`)
}

export function listMyContestProblemSubmissions(
  contestId: string, problemId: string, query: SubmissionListQuery = {},
): Promise<PageResult<Submission>> {
  return apiRequest('GET', `/contests/${contestId}/problems/${problemId}/my-submissions${buildQuery({
    page: query.page, page_size: query.page_size,
  })}`)
}
