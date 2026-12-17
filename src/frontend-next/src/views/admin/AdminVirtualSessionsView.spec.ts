import { createApp, h, nextTick, type App } from 'vue'
import { createI18n } from 'vue-i18n'
import { TooltipProvider } from 'reka-ui'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { adminGetVirtualSession, adminListVirtualSessions } from '@/api/admin'
import zh from '@/i18n/locales/zh-CN'
import AdminVirtualSessionsView from './AdminVirtualSessionsView.vue'

vi.mock('@/api/admin', () => ({
  adminGetVirtualSession: vi.fn(),
  adminListVirtualSessions: vi.fn(),
}))

let app: App | undefined

afterEach(() => {
  app?.unmount()
  document.body.innerHTML = ''
  vi.clearAllMocks()
})

const row = {
  id: 'session-fixture',
  contest_id: 'contest-fixture',
  contest_title: '星河训练赛',
  team_id: 'team-fixture',
  team_name: '青岚训练队',
  creator_id: 'creator-fixture',
  creator_nickname: '星河同学',
  participant_count: 3,
  status: 'running',
  start_time: '2026-12-18T04:00:00Z',
  end_time: '2026-12-18T06:00:00Z',
} as const

describe('AdminVirtualSessionsView', () => {
  it('applies and clears filters and opens the read-only detail', async () => {
    vi.mocked(adminListVirtualSessions).mockResolvedValue({
      items: [row],
      total: 1,
      page: 1,
      page_size: 20,
    })
    vi.mocked(adminGetVirtualSession).mockResolvedValue({
      ...row,
      created_at: row.start_time,
      finished_at: null,
      submission_count: 7,
    })
    const root = document.createElement('div')
    document.body.appendChild(root)
    app = createApp({ render: () => h(TooltipProvider, {}, () => h(AdminVirtualSessionsView)) })
    app.use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh } }))
    app.mount(root)

    await vi.waitFor(() => expect(root.textContent).toContain(row.contest_title))
    const input = root.querySelector<HTMLInputElement>('#virtual-session-title')!
    input.value = ' 星河 '
    input.dispatchEvent(new Event('input', { bubbles: true }))
    await nextTick()
    root
      .querySelector('form')!
      .dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    expect(adminListVirtualSessions).toHaveBeenLastCalledWith(
      expect.objectContaining({ title: '星河', page: 1 }),
    )
    Array.from(root.querySelectorAll('button'))
      .find((button) => button.textContent?.trim() === '重置')!
      .click()
    expect(adminListVirtualSessions).toHaveBeenLastCalledWith(
      expect.objectContaining({ title: undefined, page: 1 }),
    )
    await vi.waitFor(() => expect(input.value).toBe(''))

    root.querySelector<HTMLButtonElement>('button[aria-label="查看详情"]')!.click()
    expect(adminGetVirtualSession).toHaveBeenCalledExactlyOnceWith(row.id)
    await vi.waitFor(() => {
      const dialog = document.querySelector('[role="dialog"]')
      expect(dialog?.textContent).toContain('虚拟场次详情')
      expect(dialog?.textContent).toContain('本场虚拟提交数7')
      expect(dialog?.textContent).not.toContain('实际结束时间')
    })
  })
})
