import { createApp, defineComponent, h, nextTick, ref, type Component } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter, RouterView, useRoute } from 'vue-router'
import { provideNavigationCrumbTitles } from '@/router/navigationCrumbTitles'
import { buildNavigationCrumbs } from '@/router/navigationCrumbs'
import { describe, expect, it, vi } from 'vitest'

import en from '@/i18n/locales/en-US'
import zh from '@/i18n/locales/zh-CN'
import { apiRequest } from '@/api/http'
import { useUserStore } from '@/stores/user'
import { confirmDialog } from '@/utils/feedback'
import VirtualProblemView from '@/views/contests/VirtualProblemView.vue'
import ProblemDetailView from './ProblemDetailView.vue'
import ProblemVerifyView from './ProblemVerifyView.vue'
import VerifyInviteView from './VerifyInviteView.vue'

vi.mock('@/api/http', () => ({ apiRequest: vi.fn(), TOKEN_STORAGE_KEY: 'test-token' }))
vi.mock('@/utils/feedback', () => ({
  confirmDialog: vi.fn(async () => true),
  message: { error: vi.fn(), warning: vi.fn(), success: vi.fn() },
}))
// Mount the actual writing view and shared ProblemWorkbench; only stub the editor
// internals, heavy content and secondary dialogs that do not own the submit button.
vi.mock('@/components/common/CodeEditorImpl.vue', () => ({ default: {} }))
vi.mock('@/components/common/CodeEditor.vue', () => ({
  default: defineComponent({
    props: ['modelValue'],
    emits: ['update:modelValue'],
    setup: (props, { emit }) => () => h('textarea', {
      'data-test': 'editor', value: props.modelValue,
      onInput: (event: Event) => emit('update:modelValue', (event.target as HTMLTextAreaElement).value),
    }),
  }),
}))
vi.mock('@/components/common/SplitPane.vue', () => ({
  default: defineComponent({ setup: (_, { slots }) => () => h('div', [slots.left?.(), slots.right?.()]) }),
}))
vi.mock('@/components/ui/tooltip', () => ({
  TooltipHint: defineComponent({
    props: ['text'],
    setup: (props, { slots }) => () => h('div', { 'data-tooltip': props.text }, slots.default?.()),
  }),
}))
vi.mock('@/components/common/LanguageSelect.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/EditorSettingsDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/ProblemStatement.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/MySubmissionsDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/ContestNoticeDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/views/problems/components/VerifyInviteDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/layout/BrandMark.vue', () => ({ default: { render: () => null } }))
vi.mock('@/composables/useCodeDraft', () => ({ useCodeDraft: () => ({ restore: vi.fn() }) }))
vi.mock('@/composables/useContestNotice', () => ({
  useContestNotice: () => ({ open: ref(false), content: ref(''), updatedAt: ref(null), start: vi.fn() }),
}))

interface WritingCase {
  path: string
  pattern: string
  endpoint: string
  component?: Component
  phase?: 'scheduled' | 'running' | 'finished'
  detailEndpoint?: string
  confirmation?: string
  resultPath?: string
  initVerification?: boolean
}
const cases: WritingCase[] = [
  { path: '/user/wrong-book/p1', pattern: '/user/wrong-book/:problemId', endpoint: '/users/me/problems/p1/submissions' },
  { path: '/user/problems/p1', pattern: '/user/problems/:problemId', endpoint: '/users/me/problems/p1/submissions' },
  { path: '/problems/p1', pattern: '/problems/:problemId', endpoint: '/submissions' },
  { path: '/problem-sets/x1/problems/p1', pattern: '/problem-sets/:setId/problems/:problemId', endpoint: '/problem-sets/x1/problems/p1/submissions' },
  { path: '/teams/t1/problems/p1', pattern: '/teams/:teamId/problems/:problemId', endpoint: '/teams/t1/problems/p1/submissions' },
  { path: '/teams/t1/sets/x1/problems/p1', pattern: '/teams/:teamId/sets/:setId/problems/:problemId', endpoint: '/teams/t1/problem-sets/x1/problems/p1/submissions' },
  { path: '/orgs/o1/problems/p1', pattern: '/orgs/:orgId/problems/:problemId', endpoint: '/submissions' },
  { path: '/contests/c1/problems/p1', pattern: '/contests/:cid/problems/:problemId', endpoint: '/contests/c1/problems/p1/submissions?test_only=true', phase: 'scheduled', detailEndpoint: '/contests/c1', confirmation: 'Test submission' },
  { path: '/contests/c1/problems/p1', pattern: '/contests/:cid/problems/:problemId', endpoint: '/contests/c1/problems/p1/submissions', phase: 'running', detailEndpoint: '/contests/c1' },
  { path: '/teams/t1/contests/c1/problems/p1', pattern: '/teams/:teamId/contests/:cid/problems/:problemId', endpoint: '/teams/t1/contests/c1/problems/p1/submissions?test_only=true', phase: 'scheduled', detailEndpoint: '/teams/t1/contests/c1', confirmation: 'Test submission' },
  { path: '/teams/t1/contests/c1/problems/p1', pattern: '/teams/:teamId/contests/:cid/problems/:problemId', endpoint: '/teams/t1/contests/c1/problems/p1/submissions', phase: 'finished', detailEndpoint: '/teams/t1/contests/c1' },
  { path: '/contests/c1/virtual/v1/problems/p1', pattern: '/contests/:cid/virtual/:virtualId/problems/:problemId', endpoint: '/contests/c1/virtual-sessions/v1/problems/p1/submissions', component: VirtualProblemView },
  { path: '/teams/t1/contests/c1/virtual/v1/problems/p1', pattern: '/teams/:teamId/contests/:cid/virtual/:virtualId/problems/:problemId', endpoint: '/contests/c1/virtual-sessions/v1/problems/p1/submissions', component: VirtualProblemView },
  { path: '/user/contests/public/c1/problems/p1', pattern: '/user/contests/public/:cid/problems/:problemId', endpoint: '/contests/c1/problems/p1/submissions', phase: 'finished', detailEndpoint: '/contests/c1' },
  { path: '/user/contests/team/t1/c1/problems/p1', pattern: '/user/contests/team/:teamId/:cid/problems/:problemId', endpoint: '/teams/t1/contests/c1/problems/p1/submissions', phase: 'finished', detailEndpoint: '/teams/t1/contests/c1' },
  { path: '/user/contests/public/c1/virtual/v1/problems/p1', pattern: '/user/contests/public/:cid/virtual/:virtualId/problems/:problemId', endpoint: '/contests/c1/virtual-sessions/v1/problems/p1/submissions', component: VirtualProblemView },
  { path: '/user/contests/team/t1/c1/virtual/v1/problems/p1', pattern: '/user/contests/team/:teamId/:cid/virtual/:virtualId/problems/:problemId', endpoint: '/contests/c1/virtual-sessions/v1/problems/p1/submissions', component: VirtualProblemView },
  { path: '/teams/t1/homeworks/h1/problems/p1', pattern: '/teams/:teamId/homeworks/:homeworkId/problems/:problemId', endpoint: '/teams/t1/homeworks/h1/problems/p1/submissions', detailEndpoint: '/teams/t1/homeworks/h1', confirmation: 'Submit homework' },
  { path: '/admin/problems/p1/edit/verify', pattern: '/admin/problems/:id/edit/verify', endpoint: '/problems/p1/verify', component: ProblemVerifyView, initVerification: true, resultPath: '/problems/p1/submissions/s1' },
  { path: '/orgs/o1/problems/p1/edit/verify', pattern: '/orgs/:orgId/problems/:problemId/edit/verify', endpoint: '/problems/p1/verify', component: ProblemVerifyView, initVerification: true, resultPath: '/orgs/o1/problems/p1/submissions/s1' },
  { path: '/verify/invite-1', pattern: '/verify/:token', endpoint: '/problems/p1/verify', component: VerifyInviteView, confirmation: 'Submit verification' },
]

describe('writing-page primary submission label', () => {
  it.each(cases)('keeps a localized fixed label in $path ($phase)', async (entry) => {
    let finish!: (result: { submission_id: string; status: string }) => void
    const pending = new Promise<{ submission_id: string; status: string }>((resolve) => { finish = resolve })
    const problem = {
      id: 'p1', problem_id: 'p1', problem_title: 'Example', title: 'Example',
      allowed_languages: ['cpp17'], samples: [], can_manage: true,
      status: 'draft', visibility: 'private', is_verified: false, can_view_editorial: entry.phase === 'finished',
      time_limit_ms: 1000, memory_limit_mb: 256, tags: [],
    }
    vi.mocked(apiRequest).mockReset().mockImplementation(async (method, url, body) => {
      if (method === 'GET') {
        if (url === entry.detailEndpoint) return { status: entry.phase, can_submit: true, can_test: entry.phase === 'scheduled' } as never
        return { ...problem } as never
      }
      if (method === 'POST' && url === entry.endpoint) {
        if (entry.initVerification && body !== null && typeof body === 'object' && !('code' in body)) return { verification_id: 'v1' } as never
        return pending as never
      }
      throw new Error(`Unexpected API: ${method} ${url}`)
    })
    vi.mocked(confirmDialog).mockClear()
    const component = entry.component ?? ProblemDetailView
    const resultPath = entry.resultPath ?? `${entry.path}/submissions/s1`
    const router = createRouter({ history: createMemoryHistory(), routes: [
      { path: entry.pattern, component },
      { path: resultPath, component: { render: () => null } },
      { path: '/', component: { render: () => null } },
    ] })
    await router.push(entry.path)
    const pinia = createPinia()
    useUserStore(pinia).token = 'test'
    const i18n = createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh, 'en-US': en } })
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp(component).use(router).use(pinia).use(i18n)
    app.mount(host)
    const button = (label: string) => host.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)
    const assertLabel = (label: string, disabled: boolean) => {
      const submit = button(label)!
      expect(submit?.textContent?.trim()).toBe(label)
      expect(submit.disabled).toBe(disabled)
      expect(submit.closest('[data-tooltip]')?.getAttribute('data-tooltip')).toBe(label)
      return submit
    }
    try {
      await vi.waitFor(() => assertLabel('提交代码', true))
      expect(button('自测运行')).not.toBeNull()
      const badgeTexts = Array.from(host.querySelectorAll('[data-slot=badge]'), (badge) => badge.textContent?.trim())
      expect(badgeTexts.includes('私有')).toBe(entry.initVerification === true)
      expect(badgeTexts.includes('草稿')).toBe(entry.initVerification === true)
      i18n.global.locale.value = 'en-US'
      await nextTick()
      assertLabel('Submit code', true)
      expect(button('Self-test run')).not.toBeNull()

      const editor = host.querySelector<HTMLTextAreaElement>('[data-test="editor"]')!
      editor.value = 'int main(){}'
      editor.dispatchEvent(new Event('input', { bubbles: true }))
      await nextTick()
      assertLabel('Submit code', false).click()
      await vi.waitFor(() => {
        expect(apiRequest).toHaveBeenCalledWith('POST', entry.endpoint, expect.objectContaining({ code: 'int main(){}' }))
        assertLabel('Submit code', true)
      })
      if (!entry.initVerification) {
        const label = entry.confirmation ?? 'Submit code'
        expect(confirmDialog).toHaveBeenCalledWith(expect.objectContaining({ title: label, positiveText: label }))
      }
      i18n.global.locale.value = 'zh-CN'
      await nextTick()
      assertLabel('提交代码', true)
      finish({ submission_id: 's1', status: 'pending' })
      await vi.waitFor(() => expect(router.currentRoute.value.path).toBe(resultPath))
    } finally {
      app.unmount()
      host.remove()
    }
  })
})


describe('problem set breadcrumb in a fresh tab', () => {
  it.each([
    { path: '/problem-sets/x1/problems/p1', pattern: '/problem-sets/:setId/problems/:problemId', setKey: '/problem-sets/x1', endpoint: '/problem-sets/x1' },
    { path: '/teams/t1/sets/x1/problems/p1', pattern: '/teams/:teamId/sets/:setId/problems/:problemId', setKey: '/teams/t1/sets/x1', endpoint: '/teams/t1/problem-sets/x1' },
  ])('loads the authorized name without blocking the editor: $path', async (entry) => {
    const problem = { id: 'p1', title: '实际题目名称', allowed_languages: ['cpp17'], samples: [], tags: [], visibility: 'public', status: 'published', time_limit_ms: 1000, memory_limit_mb: 256 }
    let resolveSet!: (value: { id: string; title: string }) => void
    const pendingSet = new Promise<{ id: string; title: string }>((resolve) => { resolveSet = resolve })
    vi.mocked(apiRequest).mockReset().mockImplementation(async (method, url) => {
      if (method === 'GET' && url === entry.endpoint + '/problems/p1') return problem as never
      if (method === 'GET' && url === entry.endpoint + '?page=1&page_size=1') return pendingSet as never
      throw new Error('Unexpected API ' + url)
    })
    const account = ref('user1')
    let titles!: ReadonlyMap<string, string>
    const root = defineComponent({
      setup() {
        titles = provideNavigationCrumbTitles(() => account.value)
        const route = useRoute()
        return () => h('div', [
          h('nav', buildNavigationCrumbs(route, (key) => key, (key) => titles.get(key)).map((crumb) => crumb.label).join(' / ')),
          h(RouterView, { key: route.path }),
        ])
      },
    })
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: entry.pattern, component: ProblemDetailView }] })
    await router.push(entry.path)
    const pinia = createPinia()
    useUserStore(pinia).token = 'test'
    const i18n = createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh, 'en-US': en } })
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp(root).use(router).use(pinia).use(i18n)
    app.mount(host)
    try {
      await vi.waitFor(() => expect(host.querySelector('[data-test="editor"]')).not.toBeNull())
      expect(titles.get(entry.setKey)).toBeUndefined()
      expect(apiRequest).toHaveBeenCalledWith('GET', entry.endpoint + '?page=1&page_size=1')
      resolveSet({ id: 'x1', title: '实际题单名称' })
      await vi.waitFor(() => expect(host.querySelector('nav')?.textContent).toContain('实际题单名称 / 实际题目名称'))
      expect(titles.get(entry.path)).toBe('实际题目名称')
      expect(titles.get(entry.setKey)).toBe('实际题单名称')
      account.value = 'user2'
      expect(titles.size).toBe(0)
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
