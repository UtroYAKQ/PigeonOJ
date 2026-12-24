import { createApp, defineComponent, h, nextTick } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { beforeEach, expect, it, vi } from 'vitest'

import { userRoutes } from '@/router/routes/user'
import { apiRequest } from '@/api/http'
import zh from '@/i18n/locales/zh-CN'

vi.mock('@/api/http', () => ({ apiRequest: vi.fn(), TOKEN_STORAGE_KEY: 'pigeonoj.token' }))
vi.mock('@/utils/feedback', () => ({
  confirmDialog: vi.fn(async () => true),
  message: { error: vi.fn(), warning: vi.fn() },
}))
vi.mock('@/components/common/CodeEditorImpl.vue', () => ({ default: {} }))
vi.mock('@/components/problem/MySubmissionsDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/ContestNoticeDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/composables/useCodeDraft', () => ({ useCodeDraft: () => ({ restore: vi.fn() }) }))
vi.mock('@/components/problem/ProblemWorkbench.vue', () => ({
  default: defineComponent({
    props: ['problem', 'code'],
    emits: ['self-test', 'update:code'],
    setup: (props, { emit }) => () => h('div', [
      h('div', { 'data-title': props.problem.id }, props.problem.title),
      h('textarea', {
        value: props.code,
        onInput: (e: Event) => emit('update:code', (e.target as HTMLTextAreaElement).value),
      }),
      h('button', { onClick: () => emit('self-test') }, 'run self-test'),
    ]),
  }),
}))
vi.mock('@/components/submission/SubmissionResultPage.vue', () => ({
  default: defineComponent({
    props: ['submission'],
    setup: (props) => () => h('div', { 'data-submission': props.submission?.id }, props.submission?.code),
  }),
}))

async function makeApp(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: RouterView, children: userRoutes }],
  })
  await router.push(path)
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(RouterView)
    .use(router)
    .use(createPinia())
    .use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh } }))
  app.mount(host)
  return { router, host, cleanup: () => { app.unmount(); host.remove() } }
}

beforeEach(() => vi.clearAllMocks())

it('reloads the personal workbench on a different problem path, but not a query-only change', async () => {
  vi.mocked(apiRequest).mockImplementation(async (method, url) => {
    if (method === 'GET' && url === '/users/me/problems/A')
      return { id: 'A', title: 'problem-A', allowed_languages: ['cpp17'] } as never
    if (method === 'GET' && url === '/users/me/problems/B')
      return { id: 'B', title: 'problem-B', allowed_languages: ['cpp17'] } as never
    if (method === 'POST') return { status: 'accepted', output: '' } as never
    throw Error('Unexpected ' + method + ' ' + url)
  })
  const { router, host, cleanup } = await makeApp('/user/problems/A')
  try {
    await vi.waitFor(() => expect(host.querySelector('[data-title="A"]')).toBeTruthy())
    const edit = async (value: string) => {
      const input = host.querySelector('textarea')!
      input.value = value
      input.dispatchEvent(new Event('input', { bubbles: true }))
      await nextTick()
    }
    await edit('A source')
    await router.push('/user/problems/A?view=code')
    await nextTick()
    expect(host.querySelector('textarea')?.value).toBe('A source')
    expect(vi.mocked(apiRequest).mock.calls.filter(([, url]) => url === '/users/me/problems/A')).toHaveLength(1)

    await router.push('/user/problems/B')
    await vi.waitFor(() => expect(host.querySelector('[data-title="B"]')).toBeTruthy())
    expect(host.querySelector('[data-title="A"]')).toBeNull()
    expect(host.querySelector('textarea')?.value).toBe('')
    await edit('B source')
    host.querySelector('button')!.click()
    await vi.waitFor(() => expect(apiRequest).toHaveBeenCalledWith(
      'POST', '/users/me/problems/B/run-code', { code: 'B source', language: 'cpp17', input: '' },
    ))
  } finally {
    cleanup()
  }
})

it('loads the new submission result when the personal submission route changes', async () => {
  vi.mocked(apiRequest).mockImplementation(async (method, url) => {
    if (method === 'GET' && url === '/submissions/A')
      return { id: 'A', code: 'A source', status: 'accepted' } as never
    if (method === 'GET' && url === '/submissions/B')
      return { id: 'B', code: 'B source', status: 'accepted' } as never
    throw Error('Unexpected ' + method + ' ' + url)
  })
  const { router, host, cleanup } = await makeApp('/user/submissions/A')
  try {
    await vi.waitFor(() => expect(host.querySelector('[data-submission="A"]')).toBeTruthy())
    await router.push('/user/submissions/B')
    await vi.waitFor(() => expect(host.querySelector('[data-submission="B"]')?.textContent).toBe('B source'))
    expect(host.querySelector('[data-submission="A"]')).toBeNull()
  } finally {
    cleanup()
  }
})
