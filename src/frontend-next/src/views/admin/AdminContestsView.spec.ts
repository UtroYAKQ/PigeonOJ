import { createApp, h } from 'vue'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { VNodeChild } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const { push } = vi.hoisted(() => ({ push: vi.fn() }))

vi.mock('vue-router', () => ({
  useRouter: () => ({ push }),
  useRoute: () => ({ path: '/admin/contests', query: {} }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@lucide/vue', () => ({ Plus: { template: '<span />' }, Trash2: { template: '<svg />' } }))
vi.mock('@/utils/format', () => ({ formatDateTime: () => 'time' }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))
vi.mock('@/api/admin', () => ({
  adminListContests: vi.fn(),
  adminDeletableIds: vi.fn().mockResolvedValue([]),
}))
vi.mock('@/components/common/WorkbenchShell.vue', () => ({
  default: { template: '<div><slot name="toolbar" /><slot /></div>' },
}))
vi.mock('@/components/common/SearchFilterBar.vue', () => ({
  default: { template: '<div><slot /><slot name="actions" /></div>' },
}))
vi.mock('@/components/common/RefreshButton.vue', () => ({
  default: { template: '<button />' },
}))
vi.mock('@/components/common/BaseAvatar.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/components/common/ToneBadge.vue', () => ({ default: { template: '<span />' } }))
vi.mock('@/components/contests/ContestStatusBadge.vue', () => ({
  default: { template: '<span />' },
}))
vi.mock('@/components/ui/button', () => ({ Button: { template: '<button><slot /></button>' } }))
vi.mock('@/components/ui/select', () => ({
  Select: { template: '<div><slot /></div>' },
  SelectContent: { template: '<div><slot /></div>' },
  SelectItem: { template: '<div><slot /></div>' },
  SelectTrigger: { template: '<div><slot /></div>' },
  SelectValue: { template: '<span />' },
}))
vi.mock('@/components/common/PaginatedTable.vue', async () => {
  const { h } = await import('vue')
  return {
    default: {
      props: ['columns', 'data', 'rowClick'],
      setup(props: {
        columns: Array<{ cell?: (row: unknown, index: number) => VNodeChild }>
        data: unknown[]
        rowClick?: (row: unknown) => void
      }) {
        return () =>
          h(
            'div',
            { class: 'table' },
            props.data.map((row) =>
              h(
                'div',
                { class: 'row', onClick: () => props.rowClick?.(row) },
                props.columns.map((column) =>
                  h('div', { class: 'cell' }, column.cell?.(row, 0) ?? ''),
                ),
              ),
            ),
          )
      },
    },
  }
})
import { adminListContests } from '@/api/admin'
import AdminContestsView from './AdminContestsView.vue'
import type { ContestSummary } from '@/types'

const row: ContestSummary = {
  id: 'c1',
  title: 'Team Contest',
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
}

describe('AdminContestsView', () => {
  beforeEach(() => {
    vi.mocked(adminListContests).mockResolvedValue({
      items: [row],
      total: 1,
      page: 1,
      page_size: 20,
    })
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('进行中的比赛禁用删除，点击比赛行进入详情', async () => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp({
      render: () => h(TooltipProvider, null, { default: () => h(AdminContestsView) }),
    })
    app.mount(host)
    await vi.waitFor(() => expect(host.textContent).toContain('Team Contest'))
    expect(host.querySelector('.row')?.textContent).not.toContain('contests.tools.realBoard')
    expect(host.querySelector<HTMLButtonElement>('.row button')?.disabled).toBe(true)
    host.querySelector<HTMLElement>('.row')?.click()
    expect(push).toHaveBeenCalledWith('/admin/contests/c1/tools')
    app.unmount()
    host.remove()
  })
})
