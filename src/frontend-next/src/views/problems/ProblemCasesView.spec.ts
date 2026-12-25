import { createApp, defineComponent, h } from 'vue'
import { expect, it, vi } from 'vitest'
import ProblemCasesView from './ProblemCasesView.vue'
import { getProblem, getProblemSpj, getProblemTestCases, patchTestCases } from '@/api/problems'
import type { ProblemDetail } from '@/types'

const { push } = vi.hoisted(() => ({ push: vi.fn() }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: 'p1' } }),
  useRouter: () => ({ push }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (s: string) => s }) }))
vi.mock('@/api/problems', () => ({
  getProblem: vi.fn(), getProblemSpj: vi.fn(), getProblemTestCases: vi.fn(),
  patchTestCases: vi.fn(), replaceSamples: vi.fn(), replaceProblemSpj: vi.fn(), deleteProblemSpj: vi.fn(),
}))
vi.mock('@/api/orgs', () => ({ getOrgProblem: vi.fn() }))
vi.mock('@/api/teams', () => ({ getTeamProblem: vi.fn() }))
vi.mock('@/utils/feedback', () => ({ confirmDialog: vi.fn(), message: { error: vi.fn(), success: vi.fn() } }))
vi.mock('@/components/common/CodeEditor.vue', () => ({ default: { render: () => null } }))
vi.mock('@/views/problems/components/SamplesSection.vue', () => ({ default: { render: () => null } }))
vi.mock('@/views/problems/components/TestCasesSection.vue', () => ({
  default: defineComponent({
    emits: ['update:modelValue'],
    setup: (_, { emit }) => () => h('button', { onClick: () => emit('update:modelValue', [{ name: 'test', input: 'x', expected_output: 'y', sort_order: 1 }]) }, 'add-test'),
  }),
}))

it('save-and-exit owns its spinner, prevents duplicate writes, and keeps draft after failure', async () => {
  vi.mocked(getProblem).mockResolvedValue({ can_manage: true, allowed_languages: 'default', samples: [] } as unknown as ProblemDetail)
  vi.mocked(getProblemTestCases).mockResolvedValue({ cases: [] } as never)
  vi.mocked(getProblemSpj).mockResolvedValue({ code: null, staged: false } as never)
  let reject!: (reason: Error) => void
  vi.mocked(patchTestCases).mockReturnValue(new Promise((_, rej) => { reject = rej }))
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(ProblemCasesView) })
  app.mount(host)
  const button = (label: string) => [...host.querySelectorAll('button')].find((b) => b.textContent?.trim() === label)!
  try {
    await vi.waitFor(() => expect(button('add-test')).toBeTruthy())
    button('add-test').click()
    const exit = button('problems.wizard.saveExit')
    expect(exit.dataset.variant).toBe('outline')
    expect(button('problems.wizard.prev').dataset.variant).toBe('outline')
    exit.click()
    await vi.waitFor(() => expect(exit.getAttribute('aria-busy')).toBe('true'))
    expect(exit.disabled).toBe(true)
    expect(exit.dataset.variant).toBe('outline')
    expect(button('problems.wizard.next').getAttribute('aria-busy')).toBe('false')
    expect(button('problems.wizard.prev').disabled).toBe(true)
    exit.dispatchEvent(new MouseEvent('click'))
    expect(patchTestCases).toHaveBeenCalledTimes(1)
    reject(new Error('failed'))
    await vi.waitFor(() => expect(exit.disabled).toBe(false))
    expect(push).not.toHaveBeenCalled()
    vi.mocked(patchTestCases).mockResolvedValue({ cases: [] } as never)
    exit.click()
    await vi.waitFor(() => expect(push).toHaveBeenCalledWith('/admin/problems'))
    expect(patchTestCases).toHaveBeenCalledTimes(2)
    expect(vi.mocked(patchTestCases).mock.calls[0]).toEqual(vi.mocked(patchTestCases).mock.calls[1])
  } finally {
    app.unmount()
    host.remove()
  }
})
