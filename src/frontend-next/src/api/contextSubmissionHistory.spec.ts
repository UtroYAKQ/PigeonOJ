import { expect, it, vi } from 'vitest'
import { apiRequest, request } from './http'
import { getSubmission, listMyContestProblemSubmissions, listMyVerificationSubmissions, listSubmissions } from './judge'

vi.mock('./http', () => ({ apiRequest: vi.fn(), request: vi.fn() }))

it('keeps personal history separate from verification and contest entries', () => {
  listSubmissions({ problem_id: 'p' })
  listMyVerificationSubmissions('p', { page: 2, page_size: 10 }, 'invite')
  listMyContestProblemSubmissions('c', 'p', { page: 1 })
  expect(apiRequest).toHaveBeenCalledWith('GET', '/submissions?problem_id=p')
  expect(apiRequest).toHaveBeenCalledWith('GET', '/problems/p/verify/submissions?page=2&page_size=10&invite_token=invite')
  expect(apiRequest).toHaveBeenCalledWith('GET', '/contests/c/problems/p/my-submissions?page=1')
})

it('sends an invite only for verification result requests, not in the API URL', () => {
  getSubmission('s')
  getSubmission('s', 'invite')
  expect(apiRequest).toHaveBeenCalledWith('GET', '/submissions/s')
  expect(request).toHaveBeenCalledWith('/submissions/s', { headers: { 'X-Verification-Invite': 'invite' } })
})
