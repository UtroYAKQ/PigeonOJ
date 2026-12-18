import { createApp, h } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { getSolution, deleteSolution } from '@/api/community'
import { TooltipProvider } from '@/components/ui/tooltip'
import { confirmDialog } from '@/utils/feedback'
import SolutionDetailView from './SolutionDetailView.vue'

const { route, viewer, push } = vi.hoisted(() => ({
  push: vi.fn(),
  route: { params: { solutionId: 's1' } as Record<string, string> },
  viewer: { isAdmin: true, isLoggedIn: true, user: { id: 'reader' } },
}))

vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/stores/user', () => ({ useUserStore: () => viewer }))
vi.mock('@/api/community', () => ({ getSolution: vi.fn(), deleteSolution: vi.fn() }))
vi.mock('@/utils/feedback', () => ({ confirmDialog: vi.fn(), message: { error: vi.fn() } }))
vi.mock('./useSolutionContext', () => ({
  useSolutionContext: () => ({ solutionsBase: { value: '/problems/p1/solutions' }, fallback: { value: '/problems/p1' } }),
}))
vi.mock('@/components/community/CommentThreadAsync', () => ({
  default: { props: ['disabled'], template: '<div :data-readonly="String(disabled)" />' },
}))
vi.mock('@/components/community/CommentThread.vue', () => ({
  default: { template: '<div />' },
}))
vi.mock('@/components/community/ReportDialog.vue', () => ({
  default: { props: ['open'], template: '<div :data-report-open="String(open)" />' },
}))
vi.mock('@/components/common/UserProfileLink.vue', () => ({
  default: { props: ['nickname'], template: '<a><slot>{{ nickname }}</slot></a>' },
}))

let clean: (() => void) | undefined

async function mount() {
  const el = document.createElement('div')
  document.body.append(el)
  const app = createApp({ render: () => h(TooltipProvider, null, () => h(SolutionDetailView)) })
  app.mount(el)
  clean = () => { app.unmount(); el.remove() }
  await vi.waitFor(() => expect(el.querySelector('h1')?.textContent?.trim()).toBe('Example solution'))
  return el
}

beforeEach(() => {
  vi.clearAllMocks()
  route.params = { solutionId: 's1' }
  vi.mocked(getSolution).mockResolvedValue({
    id: 's1', problem_id: 'p1', title: 'Example solution', excerpt: '', content: 'Notes.',
    author: { id: 'writer', nickname: 'Writer' }, comment_count: 0, status: 'published',
    created_at: '2026-12-01T10:00:00Z', updated_at: '2026-12-02T10:00:00Z',
  })
  vi.mocked(confirmDialog).mockResolvedValue(false)
})

afterEach(() => { clean?.(); clean = undefined })

describe('solution detail actions', () => {
  it('puts icon-only actions beside the edit date and preserves the existing actions', async () => {
    const el = await mount()
    const report = el.querySelector<HTMLButtonElement>('button[aria-label="community.report.short"]')
    const remove = el.querySelector<HTMLButtonElement>('button[aria-label="problems.solutions.deleteTitle"]')
    expect(report?.parentElement).toBe(remove?.parentElement)
    expect(report?.parentElement?.previousElementSibling?.tagName).toBe('TIME')
    expect(report?.textContent?.trim()).toBe('')
    expect(remove?.textContent?.trim()).toBe('')
    const edit = el.querySelector<HTMLButtonElement>('header button[aria-label="action.edit"]')
    expect(edit?.parentElement).toBe(report?.parentElement)
    expect(edit?.previousElementSibling).toBe(remove)
    expect(edit?.textContent?.trim()).toBe('')
    expect(edit?.querySelector('svg')).toBeTruthy()
    edit?.click()
    expect(push).toHaveBeenCalledWith('/problems/p1/solutions/s1/edit')
    report?.click()
    await vi.waitFor(() => expect(el.querySelector('[data-report-open=true]')).toBeTruthy())
    remove?.click()
    expect(confirmDialog).toHaveBeenCalledWith(expect.objectContaining({ danger: true }))
    expect(deleteSolution).not.toHaveBeenCalled()
  })

  it('does not expose report, remove or edit actions in a read-only team view', async () => {
    route.params.teamId = 'team1'
    const el = await mount()
    expect(el.querySelector('header button')).toBeNull()
    expect(el.querySelector('[data-readonly=true]')).toBeTruthy()
  })
})
