import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { getContest } from '@/api/contests'
import { getTeamContest } from '@/api/teams'
import { registerGuards } from './guards'
import type { ContestDetail } from '@/types'

vi.mock('@/stores/user', () => ({ useUserStore: () => ({ initialized: true, isLoggedIn: true }) }))
vi.mock('@/stores/app', () => ({ useAppStore: () => ({ siteName: 'PigeonOJ' }) }))
vi.mock('@/i18n', () => ({ i18n: { global: { t: (key: string) => key } } }))
vi.mock('@/api/contests', () => ({ getContest: vi.fn() }))
vi.mock('@/api/teams', () => ({ getTeamContest: vi.fn() }))
vi.mock('@/utils/feedback', () => ({ message: { warning: vi.fn() } }))

const emptyView = { render: () => null }
function makeRouter() {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/contests/:cid/problems/:pid', component: emptyView },
    { path: '/contests/:cid/problems/:pid/solutions', component: emptyView, meta: { contestGate: true } },
    { path: '/teams/:teamId/contests/:cid/problems/:pid', component: emptyView },
    { path: '/teams/:teamId/contests/:cid/problems/:pid/solutions', component: emptyView, meta: { contestGate: true } },
  ] })
  registerGuards(router)
  return router
}

describe('contest editorial navigation uses the server phase', () => {
  afterEach(() => { vi.useRealTimers(); vi.clearAllMocks() })

  it('rejects a premature local end, and immediately permits the next server-finished snapshot', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-12-25T00:00:00Z'))
    const data = { status: 'running', server_now: '2026-12-24T00:00:00Z', end_time: '2026-12-24T01:00:00Z' } as ContestDetail
    vi.mocked(getContest).mockResolvedValueOnce(data).mockResolvedValueOnce({ ...data, status: 'finished', server_now: data.end_time })
    const router = makeRouter()
    const problem = '/contests/c/problems/p'
    const solutions = `${problem}/solutions`
    await router.push(solutions)
    expect(router.currentRoute.value.path).toBe(problem)
    await router.push(solutions)
    expect(router.currentRoute.value.path).toBe(solutions)
    expect(getContest).toHaveBeenCalledTimes(2)
  })

  it('accepts a server-finished team contest even when the device clock is behind', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-12-23T00:00:00Z'))
    vi.mocked(getTeamContest).mockResolvedValue({ status: 'finished', server_now: '2026-12-24T01:00:00Z', end_time: '2026-12-24T01:00:00Z' } as ContestDetail)
    const router = makeRouter()
    const path = '/teams/t/contests/c/problems/p/solutions'
    await router.push(path)
    expect(router.currentRoute.value.path).toBe(path)
    expect(getTeamContest).toHaveBeenCalledWith('t', 'c')
  })
})
