import { createApp, h, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import ProblemVerifyView from './ProblemVerifyView.vue'
import { getProblem, applyTestCases, publishProblem } from '@/api/problems'
import { confirmDialog } from '@/utils/feedback'
import type { ProblemDetail } from '@/types'

const { push } = vi.hoisted(() => ({ push: vi.fn() }))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: 'p1' } }),
  useRouter: () => ({ push }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (s: string) => s }) }))
vi.mock('@/api/problems', () => ({
  getProblem: vi.fn(), initVerification: vi.fn(), submitVerifyCode: vi.fn(),
  applyTestCases: vi.fn(), publishProblem: vi.fn(),
}))
vi.mock('@/api/orgs', () => ({ getOrgProblem: vi.fn() }))
vi.mock('@/api/teams', () => ({ getTeamProblem: vi.fn() }))
vi.mock('@/api/judge', () => ({ listMyVerificationSubmissions: vi.fn() }))
vi.mock('@/utils/feedback', () => ({ confirmDialog: vi.fn(), message: { error: vi.fn(), success: vi.fn() } }))
vi.mock('@/components/problem/ProblemWorkbench.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/MySubmissionsDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/views/problems/components/VerifyInviteDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/ui/tooltip', () => ({ TooltipHint: { template: '<span><slot /></span>' } }))
vi.mock('@/composables/useCodeDraft', () => ({ useCodeDraft: () => ({ restore: vi.fn() }) }))
vi.mock('@/composables/usePreferredLanguage', () => ({ readPreferredLanguage: () => 'cpp17' }))
vi.mock('@/composables/useSelfTest', () => ({
  useSelfTest: () => ({ selfTestInput: ref(''), selfTesting: ref(false), selfTestResult: ref(null), runSelfTest: vi.fn() }),
}))

const detail = { id: 'p1', can_manage: true, status: 'draft', is_verified: true, needs_reverification: false, case_status: 'active', allowed_languages: 'default' } as ProblemDetail
let dispose: (() => void) | undefined
function mount() {
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(ProblemVerifyView) })
  app.mount(host)
  dispose = () => { app.unmount(); host.remove() }
  function button(label: string) { return [...host.querySelectorAll<HTMLButtonElement>('header button')].find((b) => b.textContent?.trim() === label)! }
  return { host, button }
}
function pending<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}
beforeEach(() => vi.resetAllMocks())
afterEach(() => { dispose?.(); dispose = undefined })

describe('verification header actions', () => {
  it('unknown permission starts with placeholder; published still has disabled publish and apply', async () => {
    const request = pending<ProblemDetail>()
    vi.mocked(getProblem).mockReturnValue(request.promise)
    const { host, button } = mount()
    expect(host.querySelectorAll<HTMLButtonElement>('header button')).toHaveLength(1)
    expect(host.querySelector<HTMLButtonElement>('header button')?.disabled).toBe(false)
    expect(host.querySelector('header [aria-hidden=true]')).not.toBeNull()
    request.resolve({ ...detail, status: 'published' })
    await vi.waitFor(() => expect(button('problems.detail.publish')?.disabled).toBe(true))
    expect(button('problems.manage.applyStaged').disabled).toBe(true)
    expect(host.querySelectorAll<HTMLButtonElement>('header button')).toHaveLength(5)
    button('problems.detail.publish').click()
    expect(confirmDialog).not.toHaveBeenCalled()
  })

  it('no management permission has no actionable buttons', async () => {
    vi.mocked(getProblem).mockResolvedValue({ ...detail, can_manage: false })
    const { host } = mount()
    await vi.waitFor(() => expect(push).toHaveBeenCalled())
    expect(host.querySelectorAll<HTMLButtonElement>('header button')).toHaveLength(1)
    expect(host.querySelector<HTMLButtonElement>('header button')?.disabled).toBe(false)
  })

  it('pending apply action owns its spinner and blocks concurrent publish / navigation', async () => {
    const staged = { ...detail, case_status: 'verified', needs_reverification: true } as ProblemDetail
    vi.mocked(getProblem).mockResolvedValueOnce(staged).mockResolvedValueOnce(detail)
    const request = pending<Awaited<ReturnType<typeof applyTestCases>>>()
    vi.mocked(applyTestCases).mockReturnValue(request.promise)
    const { host, button } = mount()
    await vi.waitFor(() => expect(button('problems.manage.applyStaged')?.disabled).toBe(false))
    button('problems.manage.applyStaged').click()
    await vi.waitFor(() => expect(button('problems.manage.applyStaged').getAttribute('aria-busy')).toBe('true'))
    expect(button('problems.detail.publish').getAttribute('aria-busy')).toBe('false')
    expect([...host.querySelectorAll<HTMLButtonElement>('header button')].every((b) => b.disabled)).toBe(true)
    button('problems.manage.applyStaged').dispatchEvent(new MouseEvent('click'))
    expect(applyTestCases).toHaveBeenCalledTimes(1)
    request.resolve({} as Awaited<ReturnType<typeof applyTestCases>>)
    await vi.waitFor(() => expect(button('problems.detail.publish').disabled).toBe(false))
    expect(button('problems.manage.applyStaged').disabled).toBe(true)
  })

  it('confirmation locks actions without spinner; publish spinner only on accepted write; failed write restores actions', async () => {
    vi.mocked(getProblem).mockResolvedValue(detail)
    const confirmation = pending<boolean>()
    vi.mocked(confirmDialog).mockReturnValue(confirmation.promise)
    const request = pending<Awaited<ReturnType<typeof publishProblem>>>()
    vi.mocked(publishProblem).mockReturnValue(request.promise)
    const { button } = mount()
    await vi.waitFor(() => expect(button('problems.detail.publish')?.disabled).toBe(false))
    const publish = button('problems.detail.publish')
    publish.click()
    publish.dispatchEvent(new MouseEvent('click'))
    await vi.waitFor(() => expect(publish.disabled).toBe(true))
    expect(confirmDialog).toHaveBeenCalledTimes(1)
    expect(publish.getAttribute('aria-busy')).toBe('false')
    confirmation.resolve(true)
    await vi.waitFor(() => expect(publish.getAttribute('aria-busy')).toBe('true'))
    expect(button('action.cancel').disabled).toBe(true)
    expect(publishProblem).toHaveBeenCalledTimes(1)
    request.reject(new Error('failed'))
    await vi.waitFor(() => expect(publish.disabled).toBe(false))
    expect(push).not.toHaveBeenCalled()
  })
})
