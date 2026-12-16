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
    props: ['columns', 'items', 'emptyText'],
    methods: {
      text(column: { key: string; cell?: (row: unknown) => unknown }, row: unknown) {
        const value = column.cell ? column.cell(row) : (row as Record<string, unknown>)[column.key]
        return typeof value === 'string' || typeof value === 'number' ? String(value) : ''
      },
    },
    template:
      '<div><div v-for="row in items" :key="row.problem_id"><div v-for="column in columns" :key="column.key" :data-key="column.key">{{ text(column, row) }}</div></div></div>',
  },
}))

import type { ContestDetail } from '@/types'
import ProblemsPanel from './ProblemsPanel.vue'

const detail = {
  id: 'contest',
  rule_type: 'ACM',
  status: 'finished',
  can_view_problems: true,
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
    const app = createApp(ProblemsPanel, { detail })
    document.body.append(host)
    app.mount(host)
    try {
      const stats = Array.from(host.querySelectorAll('[data-key="stats"]')).map(
        (node) => node.textContent,
      )
      expect(stats).toEqual(['0/0', '3/5'])
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
