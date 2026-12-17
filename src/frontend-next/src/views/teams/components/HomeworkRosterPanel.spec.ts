import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'

import type { HomeworkDetail } from '@/api/homework'
import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import HomeworkRosterPanel from './HomeworkRosterPanel.vue'

const { members } = vi.hoisted(() => ({ members: vi.fn() }))
vi.mock('@/api/homework', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/homework')>()),
  homeworkApi: () => ({ members }),
}))

it('uses the saved page, filters from page one and ignores an older results request', async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  await router.push('/teams/t/homeworks/h?tab=roster&memberPage=2&memberSize=50')
  const task = {
    id: 'h',
    problems: [
      { id: 'p', title: '排序' },
      { id: 'q', title: '枚举' },
    ],
    members: [],
  } as unknown as HomeworkDetail
  const row = {
    rank: 21,
    user_id: 'a',
    nickname: '陈同学',
    solved: [],
    scores: { p: 0 },
    late: true,
  }
  let finish!: () => void
  members
    .mockReturnValueOnce(
      new Promise((resolve) => {
        finish = () => resolve({ items: [{ ...row, nickname: '旧数据' }], total: 80 })
      }),
    )
    .mockResolvedValueOnce({ items: [row], total: 1 })
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({
    render: () =>
      h(TooltipProvider, null, {
        default: () => h(HomeworkRosterPanel, { task, teamId: 't', active: true }),
      }),
  })
    .use(router)
    .use(i18n)
  try {
    app.mount(host)
    expect(members).toHaveBeenCalledWith({ page: 2, page_size: 50, keyword: undefined })
    const input = host.querySelector('input')!
    input.value = '陈'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', bubbles: true }))
    await vi.waitFor(() => expect(host.textContent).toContain('陈同学'))
    expect(members).toHaveBeenLastCalledWith({ page: 1, page_size: 50, keyword: '陈' })
    expect(router.currentRoute.value.query).toEqual({
      tab: 'roster',
      memberSize: '50',
      member: '陈',
    })
    finish()
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(host.textContent).not.toContain('旧数据')
    expect(host.textContent).toContain('补交')
    expect(host.querySelector('tbody td')?.textContent).toBe('21')
    expect(
      Array.from(host.querySelectorAll('tbody td'), (cell) => cell.textContent).slice(-2),
    ).toEqual(['0', '·'])
  } finally {
    app.unmount()
    host.remove()
  }
})
