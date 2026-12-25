import { createApp, h, nextTick, ref } from 'vue'
import { expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { listContestSubmissions } from '@/api/contests'
import { listTeamContestSubmissions } from '@/api/teams'
import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import type { ContestDetail, ContestSubmissionItem } from '@/types'
import SubmissionsPanel from './SubmissionsPanel.vue'

vi.mock('@/api/contests', () => ({ listContestSubmissions: vi.fn() }))
vi.mock('@/api/teams', () => ({ listTeamContestSubmissions: vi.fn() }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isLoggedIn: true }) }))

function row(id: string, nickname: string): ContestSubmissionItem {
  return {
    id,
    user_id: id,
    nickname,
    problem_id: 'p1',
    language: 'cpp17',
    status: 'accepted',
    rule_type: 'ACM',
    score: 100,
    time_used_ms: 1,
    memory_used_kb: 64,
    created_at: '2026-12-17T00:30:00Z',
  }
}

const detail = {
  id: 'c1',
  can_manage: false,
  submissions_scope: 'own',
  my_registration: 'registered',
  start_time: '2026-12-17T00:00:00Z',
  end_time: '2026-12-17T01:00:00Z',
  problems: [],
} as unknown as ContestDetail

it.each([null, 't1'])('reloads the active submission tab at contest end (%s)', async (teamId) => {
  vi.clearAllMocks()
  const method = vi.mocked(teamId ? listTeamContestSubmissions : listContestSubmissions)
  let resolveOwn!: (result: Awaited<ReturnType<typeof listContestSubmissions>>) => void
  method
    .mockReturnValueOnce(
      new Promise((resolve) => {
        resolveOwn = resolve
      }),
    )
    .mockResolvedValueOnce({ items: [row('s2', '其他选手')], total: 1, page: 1, page_size: 20 })

  const snapshot = ref<ContestDetail>(detail)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  const contextBase = teamId ? '/teams/t1/contests/c1' : '/contests/c1'
  await router.push(contextBase)
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({
    render: () =>
      h(TooltipProvider, null, {
        default: () =>
          h(SubmissionsPanel, { detail: snapshot.value, teamId, contextBase, active: true }),
      }),
  })
    .use(router)
    .use(i18n)
  const clock = vi.spyOn(Date, 'now').mockReturnValue(Date.parse(detail.start_time))
  try {
    app.mount(host)
    await vi.waitFor(() => expect(method).toHaveBeenCalledOnce())
    expect(host.textContent).not.toContain('仅显示你的提交')
    expect(host.querySelector('input')).toBeNull()

    // A fast browser clock alone must neither widen scope nor reload the list.
    clock.mockReturnValue(Date.parse(detail.end_time) + 60_000)
    await nextTick()
    expect(method).toHaveBeenCalledOnce()
    expect(host.textContent).not.toContain('仅显示你的提交')

    // A slow clock does not prevent applying the server’s intentional transition.
    clock.mockReturnValue(Date.parse(detail.end_time) - 60_000)
    snapshot.value = { ...detail, submissions_scope: 'all' }
    await vi.waitFor(() => expect(host.textContent).toContain('其他选手'))
    expect(method).toHaveBeenCalledTimes(2)
    expect(method.mock.lastCall?.at(-1)).toMatchObject({ page: 1 })
    expect(host.querySelector('input')).not.toBeNull()
    expect(host.textContent).not.toContain('仅显示你的提交')

    resolveOwn({ items: [row('s1', '旧响应')], total: 1, page: 1, page_size: 20 })
    await Promise.resolve()
    await nextTick()
    expect(host.textContent).not.toContain('旧响应')
    expect(host.textContent).toContain('其他选手')
  } finally {
    clock.mockRestore()
    app.unmount()
    host.remove()
  }
})

it('applies server scope to virtual records, reveals search after finish, and emits the virtual detail action', async () => {
  vi.clearAllMocks()
  const records = ref<ContestSubmissionItem[]>([])
  const snapshot = ref<ContestDetail>(detail)
  const openRecord = vi.fn()
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  await router.push('/contests/c1?virtual=v1')
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({
    render: () =>
      h(TooltipProvider, null, {
        default: () =>
          h(SubmissionsPanel, {
            detail: snapshot.value,
            teamId: null,
            contextBase: '/contests/c1',
            active: true,
            virtualRecords: records.value,
            onRecord: openRecord,
          }),
      }),
  })
    .use(router)
    .use(i18n)
  try {
    app.mount(host)
    expect(host.textContent).not.toContain('仅显示你的提交')
    expect(host.querySelector('input')).toBeNull()
    expect(listContestSubmissions).not.toHaveBeenCalled()
    expect(listTeamContestSubmissions).not.toHaveBeenCalled()

    records.value = [row('virtual-record', '虚拟参赛者')]
    await vi.waitFor(() => expect(host.textContent).toContain('虚拟参赛者'))
    snapshot.value = { ...detail, submissions_scope: 'all', status: 'finished' }
    records.value = [row('peer-record', '其他虚拟选手'), ...records.value]
    await vi.waitFor(() => expect(host.textContent).toContain('其他虚拟选手'))
    expect(host.textContent).not.toContain('仅显示你的提交')
    const input = host.querySelector<HTMLInputElement>('input')!
    expect(input).not.toBeNull()
    input.value = '其他虚拟选手'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', bubbles: true }))
    await vi.waitFor(() => expect(host.querySelectorAll('tbody tr')).toHaveLength(1))
    host.querySelector<HTMLElement>('tbody tr')?.click()
    expect(openRecord).toHaveBeenCalledWith('peer-record')
    expect(router.currentRoute.value.fullPath).toBe('/contests/c1?virtual=v1')
    snapshot.value = { ...snapshot.value, submissions_scope: 'denied' }
    await vi.waitFor(() => expect(host.textContent).not.toContain('其他虚拟选手'))
    expect(listContestSubmissions).not.toHaveBeenCalled()
    expect(listTeamContestSubmissions).not.toHaveBeenCalled()
  } finally {
    app.unmount()
    host.remove()
  }
})

it('revalidates a rejected contest scope and retries exactly once', async () => {
  vi.clearAllMocks()
  const method = vi.mocked(listContestSubmissions)
  method.mockRejectedValueOnce(new ApiError(2003, 'wait for refreshed scope', 403))
    .mockResolvedValueOnce({ items: [row('s1', '重新加载成功')], total: 1, page: 1, page_size: 20 })
  const refreshScope = vi.fn(async () => {})
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  await router.push('/contests/c1')
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({
    render: () => h(TooltipProvider, null, {
      default: () => h(SubmissionsPanel, {
        detail, teamId: null, contextBase: '/contests/c1', active: true, refreshScope,
      }),
    }),
  }).use(router).use(i18n)
  try {
    app.mount(host)
    await vi.waitFor(() => expect(host.textContent).toContain('重新加载成功'))
    expect(refreshScope).toHaveBeenCalledOnce()
    expect(method).toHaveBeenCalledTimes(2)
  } finally {
    app.unmount()
    host.remove()
  }
})
