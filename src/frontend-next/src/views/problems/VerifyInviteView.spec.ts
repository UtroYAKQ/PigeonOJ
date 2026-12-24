import { createApp, defineComponent, h, ref, type Ref } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'

import { apiRequest } from '@/api/http'
import zh from '@/i18n/locales/zh-CN'
import { useUserStore } from '@/stores/user'
import type { ProblemLanguage } from '@/types'
import VerifyInviteView from './VerifyInviteView.vue'

vi.mock('@/api/http', () => ({ apiRequest: vi.fn(), TOKEN_STORAGE_KEY: 'test-token' }))
vi.mock('@/utils/feedback', () => ({
  confirmDialog: vi.fn(async () => true),
  message: { success: vi.fn(), error: vi.fn() },
}))
vi.mock('@/layout/BrandMark.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/ProblemWorkbench.vue', () => ({
  default: defineComponent({
    props: ['submitDisabled'],
    emits: ['submit'],
    setup: (props, { emit }) => () => h('button', {
      disabled: props.submitDisabled, onClick: () => emit('submit'),
    }, '验题提交'),
  }),
}))
vi.mock('@/components/problem/MySubmissionsDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/composables/useCodeDraft', () => ({
  useCodeDraft: ({ code, language }: { code: Ref<string>; language: Ref<ProblemLanguage> }) => ({
    restore: () => { code.value = 'int main(){}'; language.value = 'cpp17' },
  }),
}))
vi.mock('@/composables/useSelfTest', () => ({
  useSelfTest: () => ({
    selfTestInput: ref(''), selfTesting: ref(false), selfTestResult: ref(null), runSelfTest: vi.fn(),
  }),
}))

it('submits invited code through the verification endpoint, not the learning endpoint', async () => {
  vi.mocked(apiRequest).mockImplementation(async (method, path) => {
    if (method === 'GET' && path === '/verify-invites/invite-1') {
      return { problem_id: 'p1', problem_title: '题目', allowed_languages: ['cpp17'] } as never
    }
    if (method === 'POST' && path === '/problems/p1/verify') {
      return { submission_id: 's1', status: 'pending' } as never
    }
    throw new Error(`Unexpected API: ${method} ${path}`)
  })
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/', component: { render: () => null } },
    { path: '/verify/:token', component: VerifyInviteView },
    { path: '/verify/:token/submissions/:id', component: { render: () => null } },
  ] })
  await router.push('/verify/invite-1')
  const pinia = createPinia()
  useUserStore(pinia).token = 'logged-in'
  const host = document.createElement('div')
  const app = createApp(VerifyInviteView).use(router).use(pinia)
    .use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh } }))
  app.mount(host)
  try {
    await vi.waitFor(() => expect(host.querySelector('button')?.disabled).toBe(false))
    host.querySelector('button')!.click()
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/verify/invite-1/submissions/s1'))
    expect(vi.mocked(apiRequest).mock.calls.filter(([method]) => method === 'POST')).toEqual([
      ['POST', '/problems/p1/verify', { language: 'cpp17', code: 'int main(){}', invite_token: 'invite-1' }],
    ])
  } finally { app.unmount() }
})
