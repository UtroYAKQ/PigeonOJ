import { expect, it, vi } from 'vitest'
import { apiRequest } from './http'
import { runContestProblemCode } from './contests'
import { runTeamContestProblemCode } from './teams'
import { virtualApi } from './virtual'

vi.mock('./http', () => ({ apiRequest: vi.fn() }))

it('keeps self-test in the actual formal, team or virtual contest context', () => {
  const body = { language: 'cpp17' as const, code: 'example', input: 'sample' }
  runContestProblemCode('c', 'p', body)
  runTeamContestProblemCode('t', 'c', 'p', body)
  virtualApi('c', 'v').run('p', body)
  expect(apiRequest).toHaveBeenCalledWith('POST', '/contests/c/problems/p/run-code', body)
  expect(apiRequest).toHaveBeenCalledWith('POST', '/teams/t/contests/c/problems/p/run-code', body)
  expect(apiRequest).toHaveBeenCalledWith('POST', '/contests/c/virtual-sessions/v/problems/p/run-code', body)
})
