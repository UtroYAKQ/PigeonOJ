import { createApp } from 'vue'
import { describe, expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@lucide/vue', () => ({
  CalendarRange: { template: '<span />' },
  Ellipsis: { template: '<span />' },
  ListChecks: { template: '<span />' },
  Loader2: { template: '<span />' },
  Users: { template: '<span />' },
}))
vi.mock('@/utils/format', () => ({ formatDateTime: () => 'time' }))
vi.mock('@/components/common/BaseAvatar.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/components/common/ToneBadge.vue', () => ({ default: { template: '<span />' } }))
vi.mock('@/components/contests/ContestCountdown.vue', () => ({
  default: { template: '<span />' },
}))
vi.mock('@/components/contests/ContestStatusBadge.vue', () => ({
  default: { template: '<span />' },
}))
vi.mock('@/components/ui/card', () => ({ Card: { template: '<div><slot /></div>' } }))
vi.mock('@/components/ui/button', () => ({
  Button: { template: '<button><slot /></button>' },
}))
vi.mock('@/components/ui/dropdown-menu', () => ({
  DropdownMenu: { template: '<div><slot /></div>' },
  DropdownMenuTrigger: { template: '<div><slot /></div>' },
  DropdownMenuContent: { template: '<div><slot /></div>' },
  DropdownMenuItem: {
    props: ['disabled'],
    template: '<button :disabled="disabled"><slot /></button>',
  },
}))

import ContestHeader from './ContestHeader.vue'
import type { ContestDetail } from '@/types'

const detail: ContestDetail = {
  id: 'c1',
  title: 'Contest',
  contest_type: 'team',
  rule_type: 'ACM',
  start_time: '2026-01-01T00:00:00Z',
  end_time: '2026-01-02T00:00:00Z',
  register_start_time: '2026-01-01T00:00:00Z',
  register_end_time: '2026-01-01T12:00:00Z',
  freeze_time: null,
  board_frozen: false,
  status: 'running',
  problem_count: 1,
  registered_count: 2,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  can_register: false,
  can_view_problems: true,
  can_submit: false,
  submissions_scope: 'all',
  can_manage: true,
  problems: [],
}

function mountHeader(canManage: boolean, contestType: ContestDetail['contest_type'] = 'team') {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const onTools = vi.fn()
  const onEdit = vi.fn()
  const app = createApp(ContestHeader, {
    detail: { ...detail, can_manage: canManage, contest_type: contestType },
    now: Date.now(),
    onTools,
    onEdit,
  })
  app.mount(host)
  return {
    host,
    onTools,
    onEdit,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('ContestHeader', () => {
  it('团队进行中赛事通过唯一赛事设置入口管理，不再单独展示真实榜单或赛时工具', () => {
    const { host, onEdit, unmount } = mountHeader(true)
    expect(host.textContent).not.toContain('contests.tools.realBoard')
    expect(host.textContent).not.toContain('contests.tools.title')
    const button = [...host.querySelectorAll('button')].find((item) =>
      item.textContent?.includes('contests.detail.manage'),
    )
    expect(button?.disabled).toBe(false)
    button?.dispatchEvent(new Event('select'))
    expect(onEdit).toHaveBeenCalled()
    unmount()
  })

  it('公开赛继续保留原赛时工具入口', () => {
    const { host, onTools, unmount } = mountHeader(true, 'public')
    const button = [...host.querySelectorAll('button')].find((item) =>
      item.textContent?.includes('contests.tools.title'),
    )
    expect(button).toBeTruthy()
    button?.dispatchEvent(new Event('select'))
    expect(onTools).toHaveBeenCalled()
    unmount()
  })

  it('非管理视角不展示赛事设置、赛时工具或真实榜单入口', () => {
    const { host, unmount } = mountHeader(false)
    expect(host.textContent).not.toContain('contests.detail.manage')
    expect(host.textContent).not.toContain('contests.tools.title')
    expect(host.textContent).not.toContain('contests.tools.realBoard')
    unmount()
  })
})
