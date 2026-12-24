import { createApp, defineComponent, h, nextTick, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { beforeEach, expect, it, vi } from 'vitest'

import { getBookmarkStatus, addBookmark, removeBookmark } from '@/api/problems'
import { useUserStore } from '@/stores/user'
import zh from '@/i18n/locales/zh-CN'
import ProblemWorkbench from './ProblemWorkbench.vue'
import type { ProblemWorkbenchProblem, User } from '@/types'

vi.mock('@/api/problems', () => ({
  getBookmarkStatus: vi.fn(),
  addBookmark: vi.fn(),
  removeBookmark: vi.fn(),
}))
vi.mock('@/components/common/CodeEditor.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/common/LanguageSelect.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/EditorSettingsDialog.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/problem/ProblemStatement.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/common/SplitPane.vue', () => ({
  default: defineComponent({ setup: (_, { slots }) => () => h('div', [slots.left?.(), slots.right?.()]) }),
}))
vi.mock('@/components/problem/ProblemMetaBar.vue', () => ({
  default: defineComponent({
    props: ['bookmarked', 'bookmarkable', 'bookmarking'],
    emits: ['toggle-bookmark'],
    setup: (props, { emit }) => () => props.bookmarkable
      ? h('button', {
          id: 'bookmark-action', disabled: props.bookmarking,
          onClick: () => emit('toggle-bookmark'),
        }, props.bookmarked ? 'remove' : 'add')
      : null,
  }),
}))
vi.mock('@/utils/feedback', () => ({ message: { success: vi.fn(), error: vi.fn() } }))

beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
})

function problem(id: string): ProblemWorkbenchProblem {
  return { id, title: 'title', background: '', description: '', time_limit_ms: 1000, memory_limit_mb: 256, allowed_languages: ['cpp17'], samples: [] }
}
function deferred() {
  let resolve!: (result: { bookmarked: boolean }) => void
  const promise = new Promise<{ bookmarked: boolean }>((done) => { resolve = done })
  return { promise, resolve }
}
async function mountWorkbench(initialDisabled: boolean) {
  const disabled = ref(initialDisabled)
  const currentProblem = ref(problem('A'))
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { render: () => null } }] })
  await router.push('/')
  const pinia = createPinia()
  const user = useUserStore(pinia)
  user.token = 'test'
  user.user = { id: 'u1' } as User
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(defineComponent({
    setup: () => () => h(ProblemWorkbench, {
      problem: currentProblem.value, code: '', language: 'cpp17', bookmarkDisabled: disabled.value,
    }),
  })).use(router).use(pinia).use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh } }))
  app.mount(host)
  return {
    disabled, currentProblem, user,
    button: () => host.querySelector<HTMLButtonElement>('#bookmark-action'),
    cleanup: () => { app.unmount(); host.remove(); vi.useRealTimers() },
  }
}
async function tick(ms = 0) {
  await nextTick()
  await vi.advanceTimersByTimeAsync(ms)
  await nextTick()
}

it('queries the existing bookmark when the contest phase opens the same problem to bookmarking', async () => {
  vi.useFakeTimers()
  vi.mocked(getBookmarkStatus).mockResolvedValue({ bookmarked: true })
  vi.mocked(removeBookmark).mockResolvedValue({ bookmarked: false })
  const view = await mountWorkbench(true)
  try {
    await tick(401)
    expect(view.button()).toBeNull()
    expect(getBookmarkStatus).not.toHaveBeenCalled()
    view.disabled.value = false
    await nextTick()
    expect(view.button()?.disabled).toBe(true)
    await tick(401)
    expect(getBookmarkStatus).toHaveBeenCalledWith('A')
    expect(view.button()?.textContent).toBe('remove')
    view.button()!.click()
    await tick()
    expect(removeBookmark).toHaveBeenCalledWith('A')
    expect(addBookmark).not.toHaveBeenCalled()
  } finally {
    view.cleanup()
  }
})

it('ignores an old bookmark query when the problem or user changes', async () => {
  vi.useFakeTimers()
  const oldProblem = deferred()
  const oldUser = deferred()
  vi.mocked(getBookmarkStatus)
    .mockReturnValueOnce(oldProblem.promise)
    .mockReturnValueOnce(oldUser.promise)
    .mockResolvedValueOnce({ bookmarked: false })
  const view = await mountWorkbench(false)
  try {
    await tick(401)
    expect(getBookmarkStatus).toHaveBeenLastCalledWith('A')
    view.currentProblem.value = problem('B')
    await tick(401)
    expect(getBookmarkStatus).toHaveBeenLastCalledWith('B')
    view.user.user = { id: 'u2' } as User
    await tick(401)
    expect(view.button()?.textContent).toBe('add')
    oldProblem.resolve({ bookmarked: true })
    oldUser.resolve({ bookmarked: true })
    await tick()
    expect(view.button()?.textContent).toBe('add')
    expect(view.button()?.disabled).toBe(false)
  } finally {
    view.cleanup()
  }
})

it('ignores the old mutation response after switching to a different problem', async () => {
  vi.useFakeTimers()
  const oldMutation = deferred()
  vi.mocked(getBookmarkStatus).mockResolvedValue({ bookmarked: false })
  vi.mocked(addBookmark).mockReturnValueOnce(oldMutation.promise)
  const view = await mountWorkbench(false)
  try {
    await tick(401)
    view.button()!.click()
    await tick()
    expect(addBookmark).toHaveBeenCalledWith('A')
    view.currentProblem.value = problem('B')
    await tick(401)
    oldMutation.resolve({ bookmarked: true })
    await tick()
    expect(view.button()?.textContent).toBe('add')
    expect(view.button()?.disabled).toBe(false)
  } finally {
    view.cleanup()
  }
})
