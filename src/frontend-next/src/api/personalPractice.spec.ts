import { expect, it, vi } from 'vitest'
import { apiRequest } from './http'
import { runPersonal, submitPersonal } from './judge'

vi.mock('./http', () => ({ apiRequest: vi.fn() }))

it('keeps practice under the personal entry and omits unrelated credentials', () => {
  const body = { language: 'cpp17' as const, code: 'example' }
  runPersonal({ problem_id: 'p', ...body, invite_token: 'unused' })
  submitPersonal('p', body)
  expect(apiRequest).toHaveBeenCalledWith('POST', '/users/me/problems/p/run-code', { ...body, input: '' })
  expect(apiRequest).toHaveBeenCalledWith('POST', '/users/me/problems/p/submissions', body)
})
