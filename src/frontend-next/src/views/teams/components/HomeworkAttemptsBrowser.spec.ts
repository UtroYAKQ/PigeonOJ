import { createApp, h, nextTick, ref } from 'vue'
import { expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import type { HomeworkAttempt } from '@/api/homework'
import HomeworkAttemptsBrowser from './HomeworkAttemptsBrowser.vue'

const { attempts, submissions } = vi.hoisted(() => ({ attempts: vi.fn(), submissions: vi.fn() }))
vi.mock('@/api/homework', () => ({ homeworkApi: () => ({ attempts, submissions }) }))

function page(id: string) {
  const row = {
    id, user_id: id, nickname: id, problem_id: id, problem_title: id, language: 'cpp17',
    status: 'accepted', is_late: false, score: 100, time_used_ms: 1, memory_used_kb: 64,
    created_at: '2026-12-17T00:30:00Z',
  } as HomeworkAttempt
  return { items: [row], total: 1, page: 1, page_size: 20 }
}

it('clears own rows when scope widens, then retries an initial denied response', async () => {
  attempts.mockResolvedValueOnce(page('原先自己的记录'))
  let rejectAll!: (error: Error) => void
  submissions.mockReturnValueOnce(new Promise((_resolve, reject) => { rejectAll = reject }))
    .mockResolvedValueOnce(page('另一同学的记录'))
  const all = ref(false)
  const refreshScope = vi.fn(async () => {})
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  await router.push('/teams/t/homeworks/h')
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({
    render: () => h(TooltipProvider, null, {
      default: () => h(HomeworkAttemptsBrowser, {
        teamId: 't', homeworkId: 'h', userId: 'u', problems: [
          { id: '原先自己的记录', title: '原先自己的记录' },
          { id: '另一同学的记录', title: '另一同学的记录' },
        ],
        viewAll: all.value, refreshScope,
      }),
    }),
  }).use(router).use(i18n)
  try {
    app.mount(host)
    await vi.waitFor(() => expect(host.textContent).toContain('原先自己的记录'))
    all.value = true
    await nextTick()
    expect(host.textContent).not.toContain('原先自己的记录')
    rejectAll(new ApiError(2003, 'recheck scope', 403))
    await vi.waitFor(() => expect(host.textContent).toContain('另一同学的记录'))
    expect(refreshScope).toHaveBeenCalledOnce()
    expect(submissions).toHaveBeenCalledTimes(2)
  } finally {
    app.unmount()
    host.remove()
  }
})
