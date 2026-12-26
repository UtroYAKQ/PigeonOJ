import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'

import { useUserStore } from '@/stores/user'
import type { User, ProblemLanguage } from '@/types'
import { useCodeDraft } from './useCodeDraft'

const BASE = 'pigeonoj.codeDraft.guest.problem.cpp17'
const branchKeys = () => Object.keys(localStorage).filter(key => key.startsWith('pigeonoj.codeDraftBranch.'))
const savedTab = () => Object.fromEntries(Object.entries(window.sessionStorage))
function setTab(values: Record<string, string> = {}) {
  window.sessionStorage.clear()
  for (const [key, value] of Object.entries(values)) window.sessionStorage.setItem(key, value)
}

function mount(problemId = 'problem') {
  const scope = effectScope()
  const code = ref('')
  const language = ref<ProblemLanguage>('cpp17')
  const draft = scope.run(() => useCodeDraft({ problemId: () => problemId, code, language }))!
  draft.restore(['cpp17', 'php8.3'])
  return { scope, code, language, draft }
}
beforeEach(() => {
  localStorage.clear()
  setTab()
  setActivePinia(createPinia())
  vi.useFakeTimers()
})
afterEach(() => vi.useRealTimers())

it('keeps distinct durable same-key drafts, even when a duplicated tab inherits its recovery pointer', async () => {
  localStorage.setItem(BASE, 'original')
  const first = mount()
  await nextTick()
  const second = mount()
  await nextTick()
  expect(first.code.value).toBe('original')
  expect(second.code.value).toBe('original')

  first.code.value = 'first edit'
  await vi.advanceTimersByTimeAsync(399)
  expect(localStorage.getItem(BASE)).toBe('original')
  await vi.advanceTimersByTimeAsync(1)
  const firstTab = savedTab()
  expect(localStorage.getItem(BASE)).toBe('first edit')

  // Another browser tab has an independent sessionStorage but shared disk.
  setTab()
  second.code.value = 'second edit'
  await vi.advanceTimersByTimeAsync(400)
  const secondTab = savedTab()
  expect(localStorage.getItem(BASE)).toBe('first edit') // not overwritten by the conflict
  expect(first.code.value).toBe('first edit')
  expect(second.code.value).toBe('second edit')
  expect(branchKeys()).toHaveLength(2)
  first.scope.stop()
  second.scope.stop()

  setTab(firstTab)
  const firstReload = mount()
  await nextTick()
  expect(firstReload.code.value).toBe('first edit')

  // Browser duplicate may clone the pointer, but its writer ID is unique.
  setTab(firstTab)
  const duplicated = mount()
  await nextTick()
  expect(duplicated.code.value).toBe('first edit')
  duplicated.code.value = 'third edit'
  await vi.advanceTimersByTimeAsync(400)
  expect(branchKeys()).toHaveLength(3)
  expect(firstReload.code.value).toBe('first edit')
  duplicated.scope.stop()
  firstReload.scope.stop()

  setTab(secondTab)
  const secondReload = mount()
  expect(secondReload.code.value).toBe('second edit')
  secondReload.scope.stop()
  setTab()
  const fresh = mount()
  expect(fresh.code.value).toBe('third edit')
  fresh.scope.stop()
})

it('flushes a pending draft on pagehide under the captured old identity, never a new account', async () => {
  const userStore = useUserStore()
  userStore.user = { id: 'old-user' } as User
  const tab = mount()
  await nextTick()
  tab.code.value = 'pending old-account code'
  userStore.user = { id: 'new-user' } as User
  window.dispatchEvent(new Event('pagehide'))
  expect(localStorage.getItem('pigeonoj.codeDraft.old-user.problem.cpp17')).toBe('pending old-account code')
  expect(localStorage.getItem('pigeonoj.codeDraft.new-user.problem.cpp17')).toBeNull()
  await vi.advanceTimersByTimeAsync(400)
  expect(branchKeys()).toHaveLength(1)
  tab.scope.stop()
})

it('retains the bounded branch store and never overwrites a different problem', async () => {
  for (let i = 0; i < 40; i++) {
    localStorage.setItem('pigeonoj.codeDraftBranch.guest.old.cpp17.writer-' + i,
      JSON.stringify({ code: 'old ' + i, updatedAt: i }))
  }
  const tab = mount('new')
  await nextTick()
  tab.code.value = 'fresh problem'
  await vi.advanceTimersByTimeAsync(400)
  expect(branchKeys()).toHaveLength(40)
  expect(localStorage.getItem('pigeonoj.codeDraftBranch.guest.old.cpp17.writer-0')).toBeNull()
  expect(localStorage.getItem('pigeonoj.codeDraft.guest.new.cpp17')).toBe('fresh problem')
  const other = mount('other')
  expect(other.code.value).toBe('')
  other.scope.stop()
  tab.scope.stop()
})
