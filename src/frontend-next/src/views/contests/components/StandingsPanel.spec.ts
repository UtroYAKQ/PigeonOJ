import { createApp, nextTick } from 'vue'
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
    props: ['data', 'columns', 'loading', 'minWidth'],
    template:
      '<div :data-loading="String(loading)" :data-min-width="minWidth"><span v-for="col in columns" :key="col.key" :data-column="col.key" :data-align="col.align" :data-width="col.width" :data-min-track="col.minWidth" :data-max-track="col.maxWidth" :data-header-class="col.headerClass" :data-cell-class="col.cellClass">{{ col.title }}</span><div v-for="(row, i) in data" :key="i" class="standings-row">{{ row.nickname }}</div><slot name="pager-left" /></div>',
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

async function mountPanel(props: Record<string, unknown> = {}, empty = false) {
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
  if (empty) {
    await nextTick()
    await vi.waitFor(() => expect(host.querySelector('[data-loading]')?.getAttribute('data-loading')).toBe('false'))
  } else await vi.waitFor(() => expect(host.textContent).toContain('Alice'))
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
    expect(host.querySelector('[data-column="solved"]')?.getAttribute('data-align')).toBe('center')
    unmount()
  })

  it('show-me=false 时不插入我的成绩行', async () => {
    const { host, unmount } = await mountPanel({ showMe: false })
    expect(host.textContent).not.toContain('Me')
    expect(host.querySelectorAll('.standings-row')).toHaveLength(2)
    unmount()
  })

  it.each(['ACM', 'IOI'] as const)('赛前管理者在空榜仍能看到已授权的 %s 题列', async (rule_type) => {
    const problems = Array.from({ length: 7 }, (_, i) => ({
      problem_id: `p${i}`, letter: String.fromCharCode(65 + i), score: 100, sort_order: i, title: `Problem ${i}`,
    }))
    vi.mocked(getContestBoard).mockResolvedValue({ ...board, rule_type, rows: [], me: null })
    const { host, unmount } = await mountPanel({
      detail: { ...detail, rule_type, status: 'scheduled', can_manage: true, can_view_problems: true, problems },
    }, true)
    try {
      const cols = [...host.querySelectorAll('[data-column^="cell-"]')]
      expect(cols.map(col => col.textContent)).toEqual(problems.map(p => rule_type === 'ACM' ? p.letter : `${p.letter} · 100`))
      expect(cols.every(col => col.getAttribute('data-align') === 'center')).toBe(true)
      expect(cols.every(col => col.getAttribute('data-min-track') === '68')).toBe(true)
      expect(cols.every(col => col.getAttribute('data-max-track') === null)).toBe(true)
      expect(host.querySelector('[data-min-width]')?.getAttribute('data-min-width')).toBe('794px')
      const participant = host.querySelector('[data-column="user"]')!
      expect(participant.getAttribute('data-width')).toBe('128px')
      expect(participant.getAttribute('data-header-class')).toBeNull()
      expect(participant.getAttribute('data-cell-class')).toBeNull()
      expect(host.querySelectorAll('.standings-row')).toHaveLength(0)
    } finally { unmount() }
  })

  it.each([
    { status: 'scheduled', can_manage: false, can_view_problems: false },
    { status: 'scheduled', can_manage: false, can_view_problems: true },
    { status: 'scheduled', can_manage: true, can_view_problems: false },
    { status: 'running', can_manage: false, can_view_problems: false },
  ])('没有赛前管理权限或看题权限时不从详情生成题列 (%o)', async (permissions) => {
    vi.mocked(getContestBoard).mockResolvedValue({ ...board, rows: [], me: null })
    const { host, unmount } = await mountPanel({
      detail: {
        ...detail,
        problem_count: 7,
        problems: [{ problem_id: 'stale', letter: 'A', score: 100, sort_order: 0, title: 'Stale' }],
        ...permissions,
      },
    }, true)
    try {
      expect(host.querySelectorAll('[data-column^="cell-"]')).toHaveLength(0)
    } finally { unmount() }
  })

  it.each([false, true])('保留冻结提示与真实榜单授权，移除冗余真实榜单说明 (%s)', async (forceReveal) => {
    const { host, unmount } = await mountPanel({
      detail: { ...detail, board_frozen: true }, forceReveal,
    })
    try {
      expect(getContestBoard).toHaveBeenCalledWith(detail.id, forceReveal)
      expect(host.textContent).not.toContain('contests.board.revealHint')
      if (forceReveal) expect(host.textContent).not.toContain('contests.frozenHint')
      else expect(host.textContent).toContain('contests.frozenHint')
    } finally { unmount() }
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
  it('pauses automatic board requests in background tabs and refreshes once in foreground', async () => {
    vi.useFakeTimers()
    const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(false)
    const { unmount } = await mountPanel({ detail: { ...detail, status: 'running' } })
    try {
      expect(getContestBoard).toHaveBeenCalledTimes(1)
      hidden.mockReturnValue(true)
      document.dispatchEvent(new Event('visibilitychange'))
      await vi.advanceTimersByTimeAsync(90_000)
      expect(getContestBoard).toHaveBeenCalledTimes(1)
      hidden.mockReturnValue(false)
      document.dispatchEvent(new Event('visibilitychange'))
      await vi.advanceTimersByTimeAsync(0)
      expect(getContestBoard).toHaveBeenCalledTimes(2)
    } finally {
      unmount()
      hidden.mockRestore()
      vi.useRealTimers()
    }
  })

})
