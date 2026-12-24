import { createApp, h } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { getEditorial, listSolutions } from '@/api/community'
import ProblemSolutionsView from './ProblemSolutionsView.vue'

const { route, push } = vi.hoisted(() => ({
  route: { params: { id: 'p1' } as Record<string, string>, path: '/problems/p1/solutions', query: {} },
  push: vi.fn(),
}))
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isLoggedIn: true, user: { id: 'reader' } }) }))
vi.mock('@/api/community', () => ({ getEditorial: vi.fn(), listSolutions: vi.fn() }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))
vi.mock('@/components/common/WorkbenchShell.vue', () => ({
  default: { template: '<main><slot name="actions"/><slot/></main>' },
}))
vi.mock('@/components/common/SearchFilterBar.vue', () => ({
  default: { template: '<div><slot name="actions"/></div>' },
}))
vi.mock('@/components/common/RefreshButton.vue', () => ({ default: { template: '<span />' } }))
vi.mock('@/components/common/FilterCheckbox.vue', () => ({ default: { template: '<span />' } }))
vi.mock('@/components/common/MarkdownView.vue', () => ({
  default: { props: ['source'], template: '<div>{{ source }}</div>' },
}))
vi.mock('@/components/community/SolutionShareList.vue', () => ({ default: { template: '<div data-list/>' } }))
vi.mock('@/components/ui/tabs', () => {
  // Both panel slots are visible to test the solution page's authorization, not the tab primitive.
  const shell = { template: '<div><slot/></div>' }
  return { Tabs: shell, TabsContent: shell, TabsList: shell, TabsTrigger: shell }
})

let cleanup: (() => void) | undefined
async function mount() {
  const element = document.createElement('div')
  document.body.append(element)
  const app = createApp({ render: () => h(ProblemSolutionsView) })
  app.mount(element)
  cleanup = () => { app.unmount(); element.remove() }
  await vi.waitFor(() => expect(element.textContent).toContain('Sample editorial'))
  return element
}

function writeButton(element: HTMLElement) {
  return Array.from(element.querySelectorAll<HTMLButtonElement>('button')).find(
    button => button.textContent?.trim() === 'problems.solutions.write',
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  route.params = { id: 'p1', cid: 'c1' }
  route.path = '/contests/c1/problems/p1/solutions'
  vi.mocked(listSolutions).mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20 })
})
afterEach(() => { cleanup?.(); cleanup = undefined })

describe('problem solutions creation capability', () => {
  it('hides creation from a reader authorized solely by the contest', async () => {
    vi.mocked(getEditorial).mockResolvedValue({
      solution: 'Sample editorial', can_manage: false, can_create_solution: false,
    })
    const element = await mount()
    expect(getEditorial).toHaveBeenCalledWith('p1', 'c1')
    expect(listSolutions).toHaveBeenCalledWith('p1', expect.objectContaining({ contest_id: 'c1' }))
    expect(writeButton(element)).toBeUndefined()
  })

  it('keeps creation for a directly authorized reader in a public contest', async () => {
    vi.mocked(getEditorial).mockResolvedValue({
      solution: 'Sample editorial', can_manage: false, can_create_solution: true,
    })
    const element = await mount()
    expect(writeButton(element)).toBeTruthy()
    writeButton(element)?.click()
    expect(push).toHaveBeenCalledWith('/contests/c1/problems/p1/solutions/new')
  })

  it('keeps the team context read-only even with direct problem access', async () => {
    route.params.teamId = 't1'
    route.path = '/teams/t1/contests/c1/problems/p1/solutions'
    vi.mocked(getEditorial).mockResolvedValue({
      solution: 'Sample editorial', can_manage: false, can_create_solution: true,
    })
    const element = await mount()
    expect(writeButton(element)).toBeUndefined()
  })
})
