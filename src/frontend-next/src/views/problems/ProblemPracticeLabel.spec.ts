import { createApp, defineComponent, h } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { describe, expect, it, vi } from 'vitest'

import en from '@/i18n/locales/en-US'
import zh from '@/i18n/locales/zh-CN'
import { apiRequest } from '@/api/http'
import { confirmDialog } from '@/utils/feedback'
import ProblemDetailView from './ProblemDetailView.vue'

vi.mock('@/api/http', () => ({ apiRequest: vi.fn() }))
vi.mock('@/utils/feedback', () => ({
  confirmDialog: vi.fn(async () => true),
  message: { error: vi.fn(), warning: vi.fn() },
}))
vi.mock('@/components/common/CodeEditorImpl.vue', () => ({ default: {} }))
vi.mock('@/components/problem/ProblemWorkbench.vue', () => ({
  default: defineComponent({
    props: ['submitLabel'],
    emits: ['submit', 'update:code'],
    setup: (props, { emit }) => () => h('button', {
      onClick: () => { emit('update:code', 'int main(){}'); emit('submit') },
    }, props.submitLabel),
  }),
}))
vi.mock('@/components/problem/MySubmissionsDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/ContestNoticeDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/composables/useCodeDraft', () => ({ useCodeDraft: () => ({ restore: vi.fn() }) }))

describe('personal-practice entry', () => {
  it.each([
    ['/user/wrong-book/p1', '/user/wrong-book/:problemId', '提交为个人练习', '/users/me/problems/p1/submissions'],
    ['/user/problems/p1', '/user/problems/:problemId', '提交为个人练习', '/users/me/problems/p1/submissions'],
    ['/problems/p1', '/problems/:problemId', '提交代码', '/submissions'],
  ])('preserves the submission context at %s', async (path, pattern, label, endpoint) => {
    vi.mocked(apiRequest).mockImplementation(async (method) => method === 'GET'
      ? { id: 'p1', title: 'Example', allowed_languages: ['cpp17'] } as never
      : { submission_id: 's1', status: 'pending' } as never)
    vi.mocked(confirmDialog).mockClear()
    vi.mocked(apiRequest).mockClear()
    const router = createRouter({ history: createMemoryHistory(), routes: [
      { path: pattern, component: ProblemDetailView },
      { path: `${pattern}/submissions/:sid`, component: { render: () => null } },
    ] })
    await router.push(path)
    const host = document.createElement('div')
    const app = createApp(ProblemDetailView)
    app.use(router).use(createPinia()).use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh, 'en-US': en } }))
    document.body.appendChild(host)
    app.mount(host)
    try {
      await vi.waitFor(() => expect(host.querySelector('button')?.textContent).toBe(label))
      host.querySelector('button')!.click()
      await vi.waitFor(() => expect(router.currentRoute.value.path).toBe(`${path}/submissions/s1`))
      expect(confirmDialog).toHaveBeenCalledWith(expect.objectContaining({ title: label, positiveText: label }))
      expect(apiRequest).toHaveBeenCalledWith('POST', endpoint, expect.objectContaining({ code: 'int main(){}' }))
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
