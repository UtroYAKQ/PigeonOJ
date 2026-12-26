import { createApp } from 'vue'
import { expect, it, vi } from 'vitest'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useRoute: () => ({ path: '/admin/virtual-sessions', query: {} }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/virtual', () => ({ adminVirtualSessions: vi.fn() }))
vi.mock('@/utils/format', () => ({ formatDateTime: () => 'time' }))
vi.mock('@/components/common/WorkbenchShell.vue', () => ({
  default: { template: '<div><slot /></div>' },
}))
vi.mock('@/components/common/BaseAvatar.vue', () => ({
  default: {
    props: ['src', 'kind', 'size', 'round', 'radius', 'bordered'],
    template: '<span :data-logo="src" :data-kind="kind" :data-size="size" :data-round="round" :data-radius="radius" :data-bordered="bordered" />',
  },
}))
vi.mock('@/components/common/OverflowText.vue', () => ({
  default: { props: ['text'], template: '<span>{{ text }}</span>' },
}))
vi.mock('@/components/common/PaginatedTable.vue', async () => {
  const { h } = await import('vue')
  return {
    default: {
      props: ['columns', 'data'],
      setup(props: {
        columns: Array<{ key: string; title: string; align?: 'left' | 'center' | 'right'; cell?: (row: unknown) => import('vue').VNodeChild }>
        data: unknown[]
      }) {
        return () => h('table', [
          h('thead', [
            h('tr', props.columns.map(column => h('th', { 'data-key': column.key, 'data-align': column.align }, column.title))),
          ]),
          h('tbody', props.data.map(row =>
            h('tr', props.columns.map(column => h('td', { 'data-key': column.key, 'data-align': column.align }, column.cell?.(row) ?? ''))),
          )),
        ])
      },
    },
  }
})

import { adminVirtualSessions, type AdminVirtualSummary } from '@/api/virtual'
import AdminVirtualSessionsView from './AdminVirtualSessionsView.vue'

const publicRow: AdminVirtualSummary = {
  id: 'public-session',
  contest_id: 'public-contest',
  title: 'Algorithms Open',
  logo: 'https://example.test/contest-logo.webp',
  team_id: null,
  team_name: null,
  start_time: '2026-01-01T00:00:00Z',
  end_time: '2026-01-01T01:00:00Z',
  finished_at: null,
  status: 'running',
  running: true,
  rule_type: 'ACM',
  creator_id: 'creator',
  creator_nickname: 'Creator',
  participant_count: 3,
  submission_count: 12,
}
const teamRow: AdminVirtualSummary = {
  ...publicRow,
  id: 'team-session',
  title: 'Practice Match',
  team_id: 'team-id',
  team_name: 'Algorithms Team',
  logo: null,
}

it('puts contest avatars and source types in separate columns', async () => {
  vi.mocked(adminVirtualSessions).mockResolvedValue({
    items: [publicRow, teamRow],
    total: 2,
    page: 1,
    page_size: 20,
  })
  const host = document.createElement('div')
  const app = createApp(AdminVirtualSessionsView)
  document.body.append(host)
  app.mount(host)
  try {
    await vi.waitFor(() => expect(host.querySelectorAll('tbody tr')).toHaveLength(2))
    expect(host.querySelector('th[data-key="contest_type"]')?.textContent).toBe('contests.list.type')
    expect(host.querySelector('th[data-key="submission_count"]')?.getAttribute('data-align')).toBe('center')
    const submissionCells = [...host.querySelectorAll('td[data-key="submission_count"]')]
    expect(submissionCells).toHaveLength(2)
    expect(submissionCells.every(cell => cell.getAttribute('data-align') === 'center')).toBe(true)
    const [publicTitle, teamTitle] = [...host.querySelectorAll('td[data-key="title"]')]
    const [publicType, teamType] = [...host.querySelectorAll('td[data-key="contest_type"]')]
    expect(publicTitle?.textContent).toBe(publicRow.title)
    expect(teamTitle?.textContent).toBe(teamRow.title)
    expect(publicType?.textContent?.trim()).toBe('contests.list.typePublic')
    expect(teamType?.textContent?.trim()).toBe('contests.list.typeTeamAlgorithms Team')

    const selector = '[data-kind="contest"][data-size="28"][data-round="false"][data-radius="6"][data-bordered="true"]'
    expect(publicTitle?.querySelector(selector)?.getAttribute('data-logo')).toBe(publicRow.logo)
    expect(teamTitle?.querySelector(selector)?.hasAttribute('data-logo')).toBe(false)
  } finally {
    app.unmount()
    host.remove()
  }
})
