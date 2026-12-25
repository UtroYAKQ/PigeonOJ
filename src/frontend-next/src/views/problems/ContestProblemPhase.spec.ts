import { createApp, defineComponent, h, nextTick, ref, type Ref } from 'vue'
import { createPinia } from 'pinia'
import { createI18n, useI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { apiRequest } from '@/api/http'
import zh from '@/i18n/locales/zh-CN'
import type { ContestDetail, ProblemDetail, ProblemLanguage } from '@/types'
import { confirmDialog, message } from '@/utils/feedback'
import ProblemDetailView from './ProblemDetailView.vue'

const mocks = vi.hoisted(() => ({
  poll: null as (() => Promise<ContestDetail>) | null,
  settle: null as ((ok: boolean) => void) | null,
  restore: vi.fn(),
}))

vi.mock('@/api/http', () => ({ apiRequest: vi.fn() }))
vi.mock('@/utils/feedback', () => ({
  confirmDialog: vi.fn(() => new Promise<boolean>((resolve) => { mocks.settle = resolve })),
  message: { error: vi.fn(), warning: vi.fn() },
}))
vi.mock('@/components/common/CodeEditorImpl.vue', () => ({ default: {} }))
vi.mock('@/components/problem/ProblemWorkbench.vue', () => ({
  default: defineComponent({
    props: ['code', 'language', 'selfTestInput', 'submitDisabled', 'solutionsHref'],
    emits: ['submit', 'update:code', 'update:language', 'update:self-test-input'],
    setup: (props, { emit }) => {
      const { t } = useI18n()
      return () => h('div', [
        h('button', { disabled: props.submitDisabled, onClick: () => emit('submit') }, t('problems.detail.submit')),
        h('a', { 'data-test': 'solutions', href: props.solutionsHref }),
        h('textarea', {
          'data-test': 'code', value: props.code,
          onInput: (event: Event) => emit('update:code', (event.target as HTMLTextAreaElement).value),
        }),
        h('select', {
          value: props.language,
          onChange: (event: Event) => emit('update:language', (event.target as HTMLSelectElement).value),
        }, ['cpp17', 'python3.12'].map((value) => h('option', { value }, value))),
        h('textarea', {
          'data-test': 'input', value: props.selfTestInput,
          onInput: (event: Event) => emit('update:self-test-input', (event.target as HTMLTextAreaElement).value),
        }),
      ])
    },
  }),
}))
vi.mock('@/components/problem/MySubmissionsDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/ContestNoticeDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/composables/useCodeDraft', () => ({
  useCodeDraft: ({ code, language }: { code: Ref<string>; language: Ref<ProblemLanguage> }) => ({
    restore: () => {
      mocks.restore()
      code.value = 'int main(){}'
      language.value = 'cpp17'
    },
  }),
}))
// Simulate successive server snapshots without waiting for the real 15-second timer.
vi.mock('@/composables/useContestNotice', () => ({
  useContestNotice: ({ fetchDetail }: { fetchDetail: () => Promise<ContestDetail> }) => {
    mocks.poll = fetchDetail
    return { open: ref(false), content: ref(''), updatedAt: ref(null), start: () => {} }
  },
}))

const contestRoutes = [
  { base: '/contests/c1', pattern: '/contests/:cid' },
  { base: '/teams/t1/contests/c1', pattern: '/teams/:teamId/contests/:cid' },
]

function snapshot(status: ContestDetail['status']): ContestDetail {
  return { status, can_submit: true, can_test: status === 'scheduled',
    can_manage: true, my_registration: 'registered' } as ContestDetail
}

function problemDetail(editorial: boolean): ProblemDetail {
  return { id: 'p1', title: 'Example', allowed_languages: ['cpp17', 'python3.12'],
    can_view_editorial: editorial } as ProblemDetail
}

async function mountContest(
  route: typeof contestRoutes[number], phase: ContestDetail['status'],
  opts: { initialEditorial?: boolean } = {},
) {
  const problemPath = `${route.base}/problems/p1`
  let response = snapshot(phase)
  const problemRequests = vi.fn<() => Promise<ProblemDetail>>()
    .mockImplementation(async () => problemDetail(response.status === 'finished'))
  if (opts.initialEditorial !== undefined) {
    problemRequests.mockResolvedValueOnce(problemDetail(opts.initialEditorial))
  }
  vi.mocked(apiRequest).mockImplementation(async (method, url) => {
    if (method === 'GET' && url === route.base) return response as never
    if (method === 'GET' && url === problemPath) return await problemRequests() as never
    if (method === 'POST') return { submission_id: 's1', status: 'pending' } as never
    throw new Error(`Unexpected API call: ${method} ${url}`)
  })
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: `${route.pattern}/problems/:problemId`, component: ProblemDetailView },
    { path: `${route.pattern}/problems/:problemId/submissions/:sid`, component: { render: () => null } },
  ] })
  await router.push(problemPath)
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(ProblemDetailView)
    .use(router).use(createPinia())
    .use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh } }))
  app.mount(host)
  await vi.waitFor(() => expect(host.querySelector('button')?.disabled).toBe(false))
  const button = () => host.querySelector<HTMLButtonElement>('button')!
  const editorialHref = () => host.querySelector('[data-test="solutions"]')?.getAttribute('href')
  async function poll(status: ContestDetail['status']) {
    response = snapshot(status)
    await mocks.poll!()
    await nextTick()
  }
  async function confirm() {
    button().click()
    await vi.waitFor(() => expect(mocks.settle).not.toBeNull())
  }
  function accept() {
    const settle = mocks.settle!
    mocks.settle = null
    settle(true)
  }
  function change(selector: string, value: string, event: string) {
    const input = host.querySelector<HTMLInputElement>(selector)!
    input.value = value
    input.dispatchEvent(new Event(event, { bubbles: true }))
  }
  const posts = () => vi.mocked(apiRequest).mock.calls.filter(([method]) => method === 'POST')
  return { host, button, editorialHref, problemPath, router, poll, confirm, accept, posts,
    problemRequests, change, unmount: () => { app.unmount(); host.remove() } }
}

beforeEach(() => {
  vi.clearAllMocks()
  mocks.settle = null
  mocks.poll = null
})

describe.each(contestRoutes)('$base', (route) => {
  it('preserves test_only in the confirmed pretest request', async () => {
    const view = await mountContest(route, 'scheduled')
    try {
      expect(view.button().textContent).toBe('提交代码')
      await view.confirm()
      expect(confirmDialog).toHaveBeenCalledWith(expect.objectContaining({ title: '测试提交', positiveText: '测试提交' }))
      view.accept()
      await vi.waitFor(() => expect(view.router.currentRoute.value.path).toBe(`${view.problemPath}/submissions/s1`))
      expect(view.posts()).toEqual([
        ['POST', `${view.problemPath}/submissions?test_only=true`, { language: 'cpp17', code: 'int main(){}' }],
      ])
    } finally { view.unmount() }
  })

  it('cancels a pretest confirmation that spans the start boundary and allows a new explicit confirmation', async () => {
    const view = await mountContest(route, 'scheduled')
    try {
      await view.confirm()
      expect(confirmDialog).toHaveBeenCalledWith(expect.objectContaining({ title: '测试提交' }))
      await view.poll('running')
      expect(view.button().textContent).toBe('提交代码')
      view.accept()
      await vi.waitFor(() => expect(message.warning).toHaveBeenCalledWith('提交场景或比赛阶段已变化，请重新确认提交。'))
      expect(view.posts()).toEqual([])
      expect(view.router.currentRoute.value.path).toBe(view.problemPath)
      await view.confirm()
      expect(confirmDialog).toHaveBeenLastCalledWith(expect.objectContaining({ title: '提交代码' }))
      view.accept()
      await vi.waitFor(() => expect(view.posts()).toEqual([
        ['POST', `${view.problemPath}/submissions`, { language: 'cpp17', code: 'int main(){}' }],
      ]))
    } finally { view.unmount() }
  })

  it('retries a failed post-contest metadata refresh without losing the draft or self-test input', async () => {
    const view = await mountContest(route, 'running')
    try {
      expect(view.problemRequests).toHaveBeenCalledTimes(1)
      view.change('select', 'python3.12', 'change')
      view.change('[data-test="code"]', 'print(42)', 'input')
      view.change('[data-test="input"]', '42\n', 'input')
      await nextTick()
      expect(view.editorialHref()).toBeNull()
      view.problemRequests.mockRejectedValueOnce(new Error('temporary network error'))
      await view.poll('finished')
      await vi.waitFor(() => expect(view.problemRequests).toHaveBeenCalledTimes(2))
      expect(view.editorialHref()).toBeNull()
      await view.poll('finished')
      await vi.waitFor(() => expect(view.editorialHref()).toBe(`${view.problemPath}/solutions`))
      expect(view.problemRequests).toHaveBeenCalledTimes(3)
      expect((view.host.querySelector('[data-test="code"]') as HTMLTextAreaElement).value).toBe('print(42)')
      expect((view.host.querySelector('select') as HTMLSelectElement).value).toBe('python3.12')
      expect((view.host.querySelector('[data-test="input"]') as HTMLTextAreaElement).value).toBe('42\n')
      expect(mocks.restore).toHaveBeenCalledTimes(1)
      await view.poll('finished')
      expect(view.problemRequests).toHaveBeenCalledTimes(3)
    } finally { view.unmount() }
  })

  it('ignores a stale in-flight refresh for an earlier contest phase', async () => {
    const view = await mountContest(route, 'scheduled')
    try {
      let resolveOld!: (problem: ProblemDetail) => void
      view.problemRequests.mockReturnValueOnce(new Promise((resolve) => { resolveOld = resolve }))
      await view.poll('running')
      expect(view.problemRequests).toHaveBeenCalledTimes(2)
      await view.poll('running')
      expect(view.problemRequests).toHaveBeenCalledTimes(2)
      await view.poll('finished')
      await vi.waitFor(() => expect(view.editorialHref()).toBe(`${view.problemPath}/solutions`))
      resolveOld(problemDetail(false))
      await Promise.resolve()
      await nextTick()
      expect(view.editorialHref()).toBe(`${view.problemPath}/solutions`)
      await view.poll('finished')
      expect(view.problemRequests).toHaveBeenCalledTimes(3)
    } finally { view.unmount() }
  })

  it('reconciles parallel initial responses from either side of the end boundary', async () => {
    const view = await mountContest(route, 'finished', { initialEditorial: false })
    try {
      await vi.waitFor(() => expect(view.editorialHref()).toBe(`${view.problemPath}/solutions`))
      expect(view.problemRequests).toHaveBeenCalledTimes(2)
      expect(mocks.restore).toHaveBeenCalledTimes(1)
    } finally { view.unmount() }
  })
})

it('does not submit the old problem after navigation while confirming', async () => {
  const view = await mountContest(contestRoutes[0]!, 'running')
  try {
    await view.confirm()
    await view.router.push('/contests/c1/problems/p2')
    view.accept()
    await vi.waitFor(() => expect(message.warning).toHaveBeenCalledWith('提交场景或比赛阶段已变化，请重新确认提交。'))
    expect(view.posts()).toEqual([])
  } finally { view.unmount() }
})
