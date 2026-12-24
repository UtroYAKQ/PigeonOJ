import { expect, it, vi } from 'vitest'
import { apiRequest } from './http'
import { listMyContestProblemSubmissions, listMyVerificationSubmissions, listSubmissions } from './judge'

vi.mock('./http', () => ({ apiRequest: vi.fn() }))

it('keeps personal history separate from verification and contest entries', () => {
  listSubmissions({ problem_id: 'p' })
  listMyVerificationSubmissions('p', { page: 2, page_size: 10 }, 'invite')
  listMyContestProblemSubmissions('c', 'p', { page: 1 })
  expect(apiRequest).toHaveBeenCalledWith('GET', '/submissions?problem_id=p')
  expect(apiRequest).toHaveBeenCalledWith('GET', '/problems/p/verify/submissions?page=2&page_size=10&invite_token=invite')
  expect(apiRequest).toHaveBeenCalledWith('GET', '/contests/c/problems/p/my-submissions?page=1')
})
