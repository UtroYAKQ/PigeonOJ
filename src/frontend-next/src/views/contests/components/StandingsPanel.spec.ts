import { createApp } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useRoute: () => ({ query: {} }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isLoggedIn: true }) }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))
vi.mock('@/components/common/tone', () => ({ TONE_BADGE_CLASSES: { default: '' } }))
vi.mock('@/api/contests', () => ({
  getContestBoard: vi.fn(),
  listContestCellAccepted: vi.fn(),
}))
vi.mock('@/api/teams', () => ({
  getTeamContestBoard: vi.fn(),
  listTeamContestCellAccepted: vi.fn(),
}))
vi.mock('@/api/users', () => ({
  listUserFollowing: vi.fn().mockResolvedValue({ items: [], total: 0 }),
}))
vi.mock('@/components/common/PaginatedTable.vue', () => ({
  default: {
    props: ['data'],
    template:
      '<div><div v-for="(row, i) in data" :key="i" class="standings-row">{{ row.nickname }}</div><slot name="pager-left" /></div>',
  },
}))
vi.mock('@/components/common/SearchFilterBar.vue', () => ({
  default: { template: '<div><slot name="actions" /></div>' },
}))
vi.mock('@/components/common/RefreshButton.vue', () => ({
  default: { template: '<button />' },
}))
vi.mock('@/components/common/InlineNotice.vue', () => ({
  default: { template: '<div><slot /></div>' },
}))
vi.mock('@/views/contests/components/BoardCell.vue', () => ({
  default: { template: '<span />' },
}))
vi.mock('@/views/contests/components/CellSubmissionsDialog.vue', () => ({
  default: { template: '<div />' },
}))

import { getContestBoard } from '@/api/contests'
import StandingsPanel from './StandingsPanel.vue'
import type { Board, ContestDetail } from '@/types'

const detail: ContestDetail = {
  id: 'c1',
  title: 'Contest',
  contest_type: 'public',
  rule_type: 'ACM',
  start_time: '2026-01-01T00:00:00Z',
  end_time: '2026-01-02T00:00:00Z',
  register_start_time: '2026-01-01T00:00:00Z',
  register_end_time: '2026-01-01T12:00:00Z',
  freeze_time: null,
  board_frozen: false,
  status: 'finished',
  problem_count: 1,
  registered_count: 2,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  can_register: false,
  can_view_problems: true,
  can_submit: false,
  submissions_scope: 'all',
  can_manage: false,
  problems: [],
}

const board: Board = {
  contest_id: detail.id,
  rule_type: 'ACM',
  board_frozen: false,
  rows: [
    {
      rank: 1,
      user_id: 'u1',
      nickname: 'Alice',
      solved: 1,
      total_penalty: 10,
      total_score: 100,
      cells: [],
    },
    {
      rank: 2,
      user_id: 'u2',
      nickname: 'Bob',
      solved: 0,
      total_penalty: 0,
      total_score: 0,
      cells: [],
    },
  ],
  me: {
    rank: 3,
    user_id: 'u3',
    nickname: 'Me',
    solved: 0,
    total_penalty: 0,
    total_score: 0,
    cells: [],
  },
}

async function mountPanel(props: Record<string, unknown> = {}) {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(StandingsPanel, {
    detail,
    teamId: null,
    contextBase: '/contests/c1',
    active: true,
    refreshToken: 0,
    ...props,
  })
  app.mount(host)
  await vi.waitFor(() => expect(host.textContent).toContain('Alice'))
  return {
    host,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('StandingsPanel', () => {
  beforeEach(() => {
    vi.mocked(getContestBoard).mockResolvedValue(board)
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('未传 show-me 时默认插入我的成绩行', async () => {
    const { host, unmount } = await mountPanel()
    expect(host.textContent).toContain('Me')
    expect(host.querySelectorAll('.standings-row')).toHaveLength(3)
    unmount()
  })

  it('show-me=false 时不插入我的成绩行', async () => {
    const { host, unmount } = await mountPanel({ showMe: false })
    expect(host.textContent).not.toContain('Me')
    expect(host.querySelectorAll('.standings-row')).toHaveLength(2)
    unmount()
  })

  it('虚拟榜单直接展示本场数据，不能去拉取正式榜单', async () => {
    const { host, unmount } = await mountPanel({ virtualBoard: board })
    try {
      expect(host.textContent).toContain('Me')
      expect(getContestBoard).not.toHaveBeenCalled()
    } finally {
      unmount()
    }
  })
})
