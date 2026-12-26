import { createApp } from 'vue'
import { describe, expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/contests', () => ({ listContestProblems: vi.fn().mockResolvedValue([]) }))
vi.mock('@/api/teams', () => ({ listTeamContestProblems: vi.fn().mockResolvedValue([]) }))
vi.mock('@/components/common/InlineNotice.vue', () => ({
  default: { template: '<div><slot /></div>' },
}))
vi.mock('@/components/common/ColumnLineList.vue', () => ({
  default: {
    props: ['columns', 'items', 'emptyText', 'rowHref'],
    methods: {
      text(column: { key: string; cell?: (row: unknown) => unknown }, row: unknown) {
        const value = column.cell ? column.cell(row) : (row as Record<string, unknown>)[column.key]
        return typeof value === 'string' || typeof value === 'number' ? String(value) : ''
      },
    },
    template:
      '<div><div v-for="row in items" :key="row.problem_id" :data-href="rowHref(row)"><div v-for="column in columns" :key="column.key" :data-key="column.key" :data-align="column.align">{{ text(column, row) }}</div></div></div>',
  },
}))

import { listContestProblems } from '@/api/contests'
import { listTeamContestProblems } from '@/api/teams'
import type { ContestDetail } from '@/types'
import ProblemsPanel from './ProblemsPanel.vue'

const detail = {
  id: 'contest',
  rule_type: 'ACM',
  status: 'finished',
  can_view_problems: true,
  submissions_scope: 'own',
  can_manage: false,
  board_frozen: false,
  problems: [
    {
      problem_id: 'empty',
      letter: 'A',
      score: 0,
      sort_order: 0,
      title: 'A+B',
      accepted_count: 0,
      submission_count: 0,
    },
    {
      problem_id: 'used',
      letter: 'B',
      score: 0,
      sort_order: 1,
      title: 'C+D',
      accepted_count: 3,
      submission_count: 5,
    },
  ],
} as unknown as ContestDetail

describe('ProblemsPanel', () => {
  it('shows 0/0 instead of a dash when nobody has submitted', () => {
    const host = document.createElement('div')
    const app = createApp(ProblemsPanel, { detail, problemHref: (id: string) => "/contests/c1/problems/" + id })
    document.body.append(host)
    app.mount(host)
    try {
      const stats = Array.from(host.querySelectorAll('[data-key="stats"]')).map(
        (node) => node.textContent,
      )
      expect(stats).toEqual(['0/0', '3/5'])
      expect([...host.querySelectorAll('[data-href]')].map(el => el.getAttribute('data-href'))).toEqual(['/contests/c1/problems/empty', '/contests/c1/problems/used'])
      expect([...host.querySelectorAll('[data-key="stats"]')].every(el => el.getAttribute('data-align') === 'center')).toBe(true)
    } finally {
      app.unmount()
      host.remove()
    }
  })

  it.each(['ACM', 'IOI'] as const)('虚拟 %s 复用正式赛列并且不拉取原赛统计', (rule) => {
    const shared = { ...detail, rule_type: rule, status: 'running' as const }
    const original = document.createElement('div')
    const virtual = document.createElement('div')
    const problemHref = (id: string) => "/contests/c1/problems/" + id
    const first = createApp(ProblemsPanel, { detail: shared, problemHref })
    const second = createApp(ProblemsPanel, {
      detail: shared,
      problemHref,
      virtual: true,
      active: true,
      teamId: 'team',
    })
    first.mount(original)
    second.mount(virtual)
    try {
      expect(virtual.innerHTML).toBe(original.innerHTML)
      const keys = Array.from(virtual.querySelectorAll('[data-key]'), (el) =>
        el.getAttribute('data-key'),
      )
      const columns = ['solved', 'letter', 'title', 'stats']
      if (rule === 'IOI') columns.push('score')
      expect(keys).toEqual([...columns, ...columns])
      expect(listContestProblems).not.toHaveBeenCalled()
      expect(listTeamContestProblems).not.toHaveBeenCalled()
    } finally {
      first.unmount()
      second.unmount()
    }
  })
  it('only polls statistics while the browser tab is visible, then refreshes on return', async () => {
    vi.useFakeTimers()
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
    vi.mocked(listContestProblems).mockClear()
    const host = document.createElement('div')
    const app = createApp(ProblemsPanel, {
      detail: { ...detail, status: 'running' }, active: true,
      problemHref: (id: string) => '/contests/c1/problems/' + id,
    })
    app.mount(host)
    try {
      await vi.advanceTimersByTimeAsync(0)
      expect(listContestProblems).toHaveBeenCalledTimes(1)
      hidden.mockReturnValue(true)
      document.dispatchEvent(new Event('visibilitychange'))
      await vi.advanceTimersByTimeAsync(90_000)
      expect(listContestProblems).toHaveBeenCalledTimes(1)
      hidden.mockReturnValue(false)
      document.dispatchEvent(new Event('visibilitychange'))
      await vi.advanceTimersByTimeAsync(0)
      expect(listContestProblems).toHaveBeenCalledTimes(2)
      await vi.advanceTimersByTimeAsync(30_000)
      expect(listContestProblems).toHaveBeenCalledTimes(3)
    } finally {
      app.unmount()
      hidden.mockRestore()
      vi.useRealTimers()
    }
  })

})
