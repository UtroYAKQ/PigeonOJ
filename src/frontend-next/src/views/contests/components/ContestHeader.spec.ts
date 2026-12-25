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

function mountHeader(canViewRealBoard: boolean) {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const onViewRealBoard = vi.fn()
  const app = createApp(ContestHeader, {
    detail,
    now: Date.now(),
    canViewRealBoard,
    onViewRealBoard,
  })
  app.mount(host)
  return {
    host,
    onViewRealBoard,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('ContestHeader', () => {
  it('团队管理视角展示真实榜单入口并触发事件', () => {
    const { host, onViewRealBoard, unmount } = mountHeader(true)
    const button = [...host.querySelectorAll('button')].find((item) =>
      item.textContent?.includes('contests.tools.realBoard'),
    )
    expect(button).toBeTruthy()
    button?.dispatchEvent(new Event('select'))
    expect(onViewRealBoard).toHaveBeenCalled()
    unmount()
  })

  it('非团队管理视角隐藏真实榜单入口', () => {
    const { host, unmount } = mountHeader(false)
    expect(host.textContent).not.toContain('contests.tools.realBoard')
    unmount()
  })
})
