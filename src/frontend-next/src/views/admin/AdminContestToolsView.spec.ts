import { createApp, h, reactive } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ContestDetail, ContestSummary } from '@/types'
import { TooltipProvider } from '@/components/ui/tooltip'

const route = reactive({
  params: { cid: 'contest-a' } as { cid: string; teamId?: string },
  query: {} as Record<string, string | undefined>,
})
const roles = reactive({ isAdmin: true, isLoggedIn: true })
const replace = vi.fn(async (location: { query: typeof route.query }) => {
  route.query = location.query
})
const push = vi.fn()

vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ replace, push }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/stores/user', () => ({ useUserStore: () => roles }))
vi.mock('@/api/admin', () => ({ adminListContestRegistrations: vi.fn() }))
vi.mock('@/api/contests', () => ({
  getContest: vi.fn(),
  delayContestStart: vi.fn(),
  extendContest: vi.fn(),
  unfreezeContestBoard: vi.fn(),
  updateContestAnnouncement: vi.fn(),
  updateContestFreezeTime: vi.fn(),
}))
vi.mock('@/api/teams', () => ({
  getTeamContest: vi.fn(),
  listTeamContestRegistrations: vi.fn(),
  delayTeamContestStart: vi.fn(),
  extendTeamContest: vi.fn(),
  unfreezeTeamContestBoard: vi.fn(),
  updateTeamContestAnnouncement: vi.fn(),
  updateTeamContestFreezeTime: vi.fn(),
}))
vi.mock('@/utils/format', () => ({ formatDateTime: () => 'time' }))
vi.mock('@/utils/feedback', () => ({ confirmDialog: vi.fn(), message: { error: vi.fn(), success: vi.fn() } }))
vi.mock('./AdminContestBasicView.vue', () => ({
  default: { props: { embedded: Boolean }, template: '<div>Embedded basic {{embedded}}</div>' },
}))
vi.mock('./AdminContestArrangeView.vue', () => ({
  default: { props: { embedded: Boolean }, template: '<div>Embedded problems {{embedded}}</div>' },
}))
vi.mock('./contest-components/ContestAnnouncementCard.vue', () => ({
  default: { template: '<div>Manage announcement</div>' },
}))
vi.mock('./contest-components/ContestScheduleCard.vue', () => ({
  default: { template: '<div>Manage schedule</div>' },
}))
vi.mock('@/components/common/UserProfileLink.vue', () => ({
  default: { props: ['nickname'], template: '<a>{{nickname}}</a>' },
}))
vi.mock('@/components/common/BaseAvatar.vue', () => ({
  default: { props: ['src'], template: '<span :data-avatar="src" />' },
}))
vi.mock('@/components/common/PaginatedTable.vue', async () => {
  const { h } = await import('vue')
  return {
    default: {
      props: ['columns', 'data'],
      emits: ['update:page'],
      setup(
        props: { columns: Array<{ cell?: (row: unknown, index: number) => import('vue').VNodeChild }>; data: unknown[] },
        { emit }: { emit: (event: 'update:page', page: number) => void },
      ) {
        return () => h('div', [
          h('button', { type: 'button', class: 'next-page', onClick: () => emit('update:page', 2) }, 'Next page'),
          ...props.data.map((row, i) =>
            h('div', props.columns.map((c) => h('div', c.cell?.(row, i) ?? ''))),
          ),
        ])
      },
    },
  }
})
vi.mock('@/views/contests/components/StandingsPanel.vue', () => ({
  default: {
    props: { contextBase: String, forceReveal: Boolean },
    template: '<div :data-board-path="contextBase" :data-reveal="forceReveal"><slot name="board-mode" /></div>',
  },
}))
vi.mock('@/views/contests/components/SubmissionsPanel.vue', () => ({
  default: { props: ['contextBase'], template: '<div :data-submissions-path="contextBase" />' },
}))

import { adminListContestRegistrations } from '@/api/admin'
import { getContest, unfreezeContestBoard } from '@/api/contests'
import { confirmDialog } from '@/utils/feedback'
import { getTeamContest, listTeamContestRegistrations } from '@/api/teams'
import AdminContestToolsView from './AdminContestToolsView.vue'

const contest: ContestDetail = {
  id: 'contest-a',
  title: 'Formal Contest',
  contest_type: 'public',
  rule_type: 'ACM',
  start_time: '2026-03-01T00:00:00Z',
  end_time: '2026-03-01T02:00:00Z',
  register_start_time: '2026-02-28T12:00:00Z',
  register_end_time: '2026-03-01T01:00:00Z',
  freeze_time: null,
  board_frozen: false,
  status: 'running',
  registered_count: 21,
  problem_count: 1,
  created_at: '2026-02-27T00:00:00Z',
  updated_at: '2026-02-27T00:00:00Z',
  can_manage: true,
  can_register: false,
  can_view_problems: true,
  can_submit: false,
  submissions_scope: 'all',
  problems: [],
}

async function mount(
  run: (host: HTMLDivElement) => Promise<void>,
  waitForContest = true,
): Promise<void> {
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(TooltipProvider, null, { default: () => h(AdminContestToolsView) }) })
  app.mount(host)
  try {
    if (waitForContest) await vi.waitFor(() => expect(host.textContent).toContain('Formal Contest'))
    await run(host)
  } finally {
    app.unmount()
    host.remove()
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  route.params = { cid: 'contest-a' }
  route.query = {}
  roles.isAdmin = true
  vi.mocked(getContest).mockResolvedValue(contest)
  vi.mocked(getTeamContest).mockResolvedValue({ ...contest, contest_type: 'team' })
  vi.mocked(adminListContestRegistrations).mockImplementation(async (_id, query) => ({
    items: [{
      user_id: 'user-a', nickname: 'Actual registrant', avatar_url: '/actual-avatar.webp',
      registered_at: '2026-02-28T12:30:00Z',
    }],
    page: query?.page ?? 1,
    page_size: query?.page_size ?? 20,
    total: 21,
  }))
})

describe('AdminContestToolsView', () => {
  it('shows the management skeleton until contest detail resolves', async () => {
    let resolve!: (value: ContestDetail) => void
    vi.mocked(getContest).mockReturnValueOnce(new Promise((done) => { resolve = done }))
    await mount(async (host) => {
      const loading = host.querySelector('[role="status"]')
      expect(loading?.textContent).toContain('common.loading')
      expect(loading?.querySelector('.animate-pulse')).not.toBeNull()
      expect(loading?.querySelector('.animate-spin')).toBeNull()
      resolve(contest)
      await vi.waitFor(() => expect(host.textContent).toContain('Formal Contest'))
      expect(host.contains(loading)).toBe(false)
    }, false)
  })

  it('loads the actual roster only in the registrations tab and paginates server-side', async () => {
    await mount(async (host) => {
      expect(host.textContent).toContain('Manage announcement')
      expect(host.textContent).toContain('Manage schedule')
      expect(adminListContestRegistrations).not.toHaveBeenCalled()
      route.query = { tab: 'registrations' }
      await vi.waitFor(() => expect(host.textContent).toContain('Actual registrant'))
      expect(host.querySelector('[data-avatar="/actual-avatar.webp"]')).toBeTruthy()
      expect(adminListContestRegistrations).toHaveBeenCalledWith('contest-a', { page: 1, page_size: 20 })
      expect(host.querySelector('header button')).toBeNull()
      const input = host.querySelector('input[placeholder="teams.members.search"]')
      const refresh = input?.parentElement?.parentElement?.querySelector<HTMLButtonElement>('[aria-label="action.refresh"]')
      expect(refresh).toBeTruthy()
      vi.mocked(adminListContestRegistrations).mockClear()
      refresh?.click()
      await vi.waitFor(() => expect(adminListContestRegistrations).toHaveBeenCalledTimes(1))
      expect(getContest).toHaveBeenCalledTimes(1)
      host.querySelector<HTMLButtonElement>('.next-page')?.click()
      await vi.waitFor(() =>
        expect(adminListContestRegistrations).toHaveBeenLastCalledWith('contest-a', { page: 2, page_size: 20 }),
      )
    })
  })

  it('keeps top-level contest header free of duplicate shortcuts on every tab', async () => {
    vi.mocked(getContest).mockResolvedValue({ ...contest, status: 'scheduled' })
    await mount(async (host) => {
      const header = host.querySelector('header')!
      expect(header.querySelector('button')).toBeNull()
      expect(host.textContent).toContain('contests.tools.openContest')
      expect(host.textContent).toContain('contests.tools.copyLink')
      for (const tab of ['registrations', 'submissions', 'basic', 'problems']) {
        route.query = { tab }
        await vi.waitFor(() => expect(host.querySelector('[role=tab][data-state=active]')).not.toBeNull())
        expect(host.querySelector('header')).toBe(header)
        expect(header.querySelector('button')).toBeNull()
      }
    })
  })

  it('opens legacy settings on basic and exposes arrangement as a top-level tab', async () => {
    vi.mocked(getContest).mockResolvedValue({ ...contest, status: 'scheduled' })
    route.query = { tab: 'settings' }
    await mount(async (host) => {
      expect(host.textContent).toContain('Embedded basic true')
      expect(host.querySelectorAll('[role="tablist"]')).toHaveLength(1)
      expect(host.textContent).not.toContain('contests.tools.editContest')
      const arrange = [...host.querySelectorAll<HTMLButtonElement>('[role="tab"]')]
        .find((button) => button.textContent?.trim() === 'contests.wizard.arrange')
      expect(arrange).toBeTruthy()
      arrange?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
      await vi.waitFor(() => expect(host.textContent).toContain('Embedded problems true'))
      expect(route.query.tab).toBe('problems')
      expect(push).not.toHaveBeenCalled()
    })
  })

  it('does not display settings for a running contest or activate a stale settings link', async () => {
    route.query = { tab: 'settings' }
    await mount(async (host) => {
      expect(host.textContent).toContain('Manage announcement')
      expect(host.textContent).not.toContain('contests.tools.editContest')
      expect(host.textContent).not.toContain('Embedded basic')
    })
  })

  it('keeps the real board and submissions in the admin tab context', async () => {
    await mount(async (host) => {
      route.query = { tab: 'submissions' }
      await vi.waitFor(() => expect(host.querySelector('[data-submissions-path="/admin/contests/contest-a"]')).toBeTruthy())
      route.query = { tab: 'board' }
      await vi.waitFor(() => expect(host.querySelector('[data-board-path="/admin/contests/contest-a"][data-reveal="true"]')).toBeTruthy())
      const scrollboard = [...host.querySelectorAll('button')].find((button) => button.textContent?.includes('contests.tools.scrollboardOpen'))
      expect(scrollboard?.disabled).toBe(true)
      const unfreeze = [...host.querySelectorAll('button')].find((button) => button.textContent?.includes('contests.detail.unfreeze'))
      expect(unfreeze?.disabled).toBe(true)
    })
  })

  it('shows end-of-contest actions in the board tab, not as disabled overview buttons', async () => {
    vi.mocked(getContest).mockResolvedValue({ ...contest, status: 'finished', board_frozen: true })
    await mount(async (host) => {
      expect(host.textContent).not.toContain('Manage schedule')
      expect(host.textContent).not.toContain('contests.tools.scrollboardOpen')
      route.query = { tab: 'board' }
      await vi.waitFor(() => expect(host.textContent).toContain('contests.tools.scrollboardOpen'))
      expect(host.textContent).toContain('contests.detail.unfreeze')
    })
  })

  it('retains end-of-contest actions while saving and rejects a repeated request', async () => {
    route.query = { tab: 'board' }
    vi.mocked(getContest).mockResolvedValue({ ...contest, status: 'finished', board_frozen: true })
    vi.mocked(confirmDialog).mockResolvedValue(true)
    let complete!: (value: ContestSummary) => void
    const pending = new Promise<ContestSummary>((resolve) => { complete = resolve })
    vi.mocked(unfreezeContestBoard).mockReturnValue(pending)
    await mount(async (host) => {
      const button = () => [...host.querySelectorAll('button')]
        .find((el) => el.textContent?.includes('contests.detail.unfreeze'))!
      const scrollboard = () => [...host.querySelectorAll('button')]
        .find((el) => el.textContent?.includes('contests.tools.scrollboardOpen'))!
      expect(button().disabled).toBe(false)
      button().click()
      button().click()
      await vi.waitFor(() => expect(unfreezeContestBoard).toHaveBeenCalledTimes(1))
      expect(button().disabled).toBe(true)
      expect(button().getAttribute('aria-busy')).toBe('true')
      expect(scrollboard().disabled).toBe(true)
      vi.mocked(getContest).mockResolvedValue({ ...contest, status: 'finished', board_frozen: false })
      complete({ ...contest, status: 'finished', board_frozen: false })
      await vi.waitFor(() => expect(scrollboard().disabled).toBe(false))
      expect(button().disabled).toBe(true)
      expect(button().getAttribute('aria-busy')).toBe('false')
    })
  })

  it('omits management actions when the server denies management', async () => {
    route.params = { cid: 'contest-a', teamId: 'team-a' }
    roles.isAdmin = false
    route.query = { tab: 'board' }
    vi.mocked(getTeamContest).mockResolvedValue({ ...contest, contest_type: 'team', can_manage: false })
    await mount(async (host) => {
      expect(host.textContent).not.toContain('Manage announcement')
      expect(host.textContent).not.toContain('Manage schedule')
      expect(host.textContent).not.toContain('contests.tools.realBoard')
      expect(host.querySelector('[data-board-path]')).toBeNull()
      expect(host.textContent).not.toContain('contests.wizard.basic')
    })
  })

  it('does not request the site roster for a team manager following a registrations deep link', async () => {
    route.params = { cid: 'contest-a', teamId: 'team-a' }
    route.query = { tab: 'registrations' }
    roles.isAdmin = false
    vi.mocked(listTeamContestRegistrations).mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20 })
    await mount(async (host) => {
      expect(getTeamContest).toHaveBeenCalledWith('team-a', 'contest-a')
      await vi.waitFor(() => expect(listTeamContestRegistrations).toHaveBeenCalledWith('team-a', 'contest-a', expect.anything()))
      expect(host.textContent).toContain('contests.tools.registrations')
      expect(adminListContestRegistrations).not.toHaveBeenCalled()
      route.query = { tab: 'board' }
      await vi.waitFor(() => expect(host.querySelector('[data-board-path="/teams/team-a/contests/contest-a"][data-reveal="true"]')).toBeTruthy())
    })
  })

  it('only reveals the embedded team board after the contest starts and only in its selected tab', async () => {
    route.params = { cid: 'contest-a', teamId: 'team-a' }
    route.query = { tab: 'board' }
    roles.isAdmin = false
    vi.mocked(getTeamContest).mockResolvedValue({ ...contest, contest_type: 'team', status: 'scheduled' })
    await mount(async (host) => {
      expect(host.querySelector('[data-board-path]')).toBeNull()
      expect(host.textContent).not.toContain('contests.tools.realBoard')
    })
    vi.mocked(getTeamContest).mockResolvedValue({ ...contest, contest_type: 'team', board_frozen: true })
    await mount(async (host) => {
      expect(host.querySelector('[data-board-path="/teams/team-a/contests/contest-a"][data-reveal="true"]')).toBeTruthy()
      route.query = {}
      await vi.waitFor(() => expect(host.querySelector('[data-board-path]')).toBeNull())
    })
  })

})
