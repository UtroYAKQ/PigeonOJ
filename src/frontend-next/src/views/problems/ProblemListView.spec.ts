import { createApp } from 'vue'
import type { VNodeChild } from 'vue'
import { tableLayout } from '@/components/common/table-layout'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn(), resolve: (href: string) => ({ href }) }),
  useRoute: () => ({ path: '/problems/list', query: {} }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isAdmin: false, isLoggedIn: true }) }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))
vi.mock('@/api/problems', () => ({
  listProblems: vi.fn(),
  listActiveTags: vi.fn(),
}))
vi.mock('@/components/common/WorkbenchShell.vue', () => ({
  default: { template: '<div><slot name="toolbar" /><slot /></div>' },
}))
vi.mock('@/components/common/SearchFilterBar.vue', () => ({
  default: { template: '<div><slot /><slot name="actions" /></div>' },
}))
vi.mock('@/components/common/FilterCheckbox.vue', () => ({
  default: { props: ['modelValue', 'label'], template: '<label>{{ label }}</label>' },
}))
vi.mock('@/components/common/RefreshButton.vue', () => ({
  default: { template: '<button />' },
}))
vi.mock('@/components/problem/ProblemTagBadge.vue', () => ({
  default: { props: ['tag'], template: '<span>{{ tag.name }}</span>' },
}))
vi.mock('@/components/ui/input', () => ({
  Input: { props: ['modelValue'], template: '<input />' },
}))
vi.mock('@/components/ui/select', () => ({
  Select: { props: ['modelValue'], template: '<div><slot /></div>' },
  SelectContent: { template: '<div><slot /></div>' },
  SelectItem: { props: ['value'], template: '<div><slot /></div>' },
  SelectTrigger: { template: '<div><slot /></div>' },
  SelectValue: { props: ['placeholder'], template: '<span>{{ placeholder }}</span>' },
}))
vi.mock('@/components/common/PaginatedTable.vue', async () => {
  const { h } = await import('vue')
  return {
    default: {
      props: ['columns', 'data', 'rowHref'],
      setup(props: {
        columns: Array<{ key: string; title: string; width?: string; minWidth?: number; maxWidth?: number; cell?: (row: unknown, index: number) => VNodeChild }>
        data: unknown[]
        rowHref: (row: unknown) => string
      }) {
        return () =>
          h('div', [
            h(
              'div',
              { class: 'headers' },
              props.columns.map((column, index) => h('span', { class: 'header', 'data-width': tableLayout(props.columns.map(({ key, width, minWidth, maxWidth }) => ({ key, width, minWidth, maxWidth }))).widths[index] }, column.title)),
            ),
            h(
              'div',
              { class: 'rows' },
              props.data.map((row) =>
                h(
                  'div',
                  { class: 'row', 'data-href': props.rowHref(row) },
                  props.columns.map((column) =>
                    h('span', { class: 'cell' }, [column.cell?.(row, 0) ?? '']),
                  ),
                ),
              ),
            ),
          ])
      },
    },
  }
})

import { listActiveTags, listProblems } from '@/api/problems'
import ProblemListView from './ProblemListView.vue'
import type { ProblemSummary } from '@/types'

function row(id: string, title: string, solved: boolean | null): ProblemSummary {
  return {
    id,
    title,
    status: 'published',
    time_limit_ms: 1000,
    memory_limit_mb: 256,
    solved,
  }
}

describe('ProblemListView', () => {
  beforeEach(() => {
    vi.mocked(listProblems).mockResolvedValue({
      items: [row('1', 'Alpha', true), row('2', 'Beta', false), row('3', 'Gamma', null)],
      total: 3,
      page: 1,
      page_size: 20,
    })
    vi.mocked(listActiveTags).mockResolvedValue([])
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('题库列表展示当前用户作答状态', async () => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp(ProblemListView)
    app.mount(host)
    await vi.waitFor(() => expect(host.textContent).toContain('Alpha'))

    const headers = [...host.querySelectorAll('.header')].map((node) => node.textContent)
    const labels = [...host.querySelectorAll('[aria-label]')].map((node) =>
      node.getAttribute('aria-label'),
    )

    expect(headers).toContain('action.status')
    const tagHeader = [...host.querySelectorAll('.header')].find((node) => node.textContent === 'problems.list.tags')
    expect(tagHeader?.getAttribute('data-width')).toMatch(/^min\(560px, .*100cqi/)
    expect(labels).toContain('problems.list.solveSolved')
    expect(labels).toContain('problems.list.solveAttempted')
    expect(labels).toContain('problems.list.solveNever')
    expect([...host.querySelectorAll('.row')].map((row) => row.getAttribute('data-href'))).toEqual(['/problems/1', '/problems/2', '/problems/3'])

    app.unmount()
    host.remove()
  })
})
