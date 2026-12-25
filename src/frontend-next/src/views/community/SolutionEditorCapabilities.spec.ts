import { createApp, h } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { getEditorial, getSolution, updateSolution } from '@/api/community'
import SolutionEditorView from './SolutionEditorView.vue'

const { route, replace } = vi.hoisted(() => ({
  route: { params: { problemId: 'p1', cid: 'c1' } as Record<string, string>, path: '/contests/c1/problems/p1/solutions/new', meta: {} },
  replace: vi.fn(),
}))
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ replace }) }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/community', () => ({
  getEditorial: vi.fn(), getSolution: vi.fn(), createSolution: vi.fn(), updateSolution: vi.fn(),
}))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))
vi.mock('@/components/common/MarkdownEditor.vue', () => ({ default: { template: '<textarea />' } }))
vi.mock('@/components/common/PageShell.vue', () => ({
  default: { template: '<main><slot name="title"/><slot name="actions"/><slot/></main>' },
}))

let cleanup: (() => void) | undefined
function mount() {
  const element = document.createElement('div')
  document.body.append(element)
  const app = createApp({ render: () => h(SolutionEditorView) })
  app.mount(element)
  cleanup = () => { app.unmount(); element.remove() }
  return element
}

beforeEach(() => {
  vi.clearAllMocks()
  route.params = { problemId: 'p1', cid: 'c1' }
  route.path = '/contests/c1/problems/p1/solutions/new'
})
afterEach(() => { cleanup?.(); cleanup = undefined })

describe('solution editor' , () => {
  it('direct visits to a contest-only new-solution URL are returned to the solution list', async () => {
    vi.mocked(getEditorial).mockResolvedValue({ solution: null, can_manage: false, can_create_solution: false })
    const element = mount()
    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith('/contests/c1/problems/p1/solutions'))
    expect(element.querySelector('textarea')).toBeNull()
    expect(element.querySelector('button')).toBeNull()
  })

  it('a directly authorized user can open the editor', async () => {
    vi.mocked(getEditorial).mockResolvedValue({ solution: null, can_manage: false, can_create_solution: true })
    const element = mount()
    await vi.waitFor(() => expect(element.querySelector('textarea')).toBeTruthy())
    expect(element.querySelector('button')?.hasAttribute('disabled')).toBe(false)
    expect(replace).not.toHaveBeenCalled()
  })

  it('authorized existing solution disables unchanged save and re-enables after editing', async () => {
    route.params.solutionId = 's1'
    vi.mocked(getSolution).mockResolvedValue({ can_edit: true, title: 'Existing', content: 'Markdown' } as never)
    const element = mount()
    await vi.waitFor(() => expect(element.querySelector('textarea')).not.toBeNull())
    const button = element.querySelector('button')!
    expect(button.disabled).toBe(true)
    button.click()
    expect(updateSolution).not.toHaveBeenCalled()
    const input = element.querySelector<HTMLInputElement>('#solution-title')!
    input.value = 'Changed'
    input.dispatchEvent(new Event('input'))
    await vi.waitFor(() => expect(button.disabled).toBe(false))
    input.value = 'Existing'
    input.dispatchEvent(new Event('input'))
    await vi.waitFor(() => expect(button.disabled).toBe(true))
  })

  it('team edit URLs remain read-only', async () => {
    route.params.teamId = 't1'
    route.params.solutionId = 's1'
    route.path = '/teams/t1/contests/c1/problems/p1/solutions/s1/edit'
    const element = mount()
    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith('/teams/t1/contests/c1/problems/p1/solutions'))
    expect(getSolution).not.toHaveBeenCalled()
    expect(element.querySelector('textarea')).toBeNull()
  })
})
