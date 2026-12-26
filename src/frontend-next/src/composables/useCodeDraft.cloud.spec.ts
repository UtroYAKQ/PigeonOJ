import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'
import { useUserStore } from '@/stores/user'
import type { User, ProblemLanguage } from '@/types'
import type { DraftContext } from '@/api/codeDrafts'
import { useCodeDraft } from './useCodeDraft'
import { message } from '@/utils/feedback'
import { ApiError } from '@/api/http'
import { codeDraftRequest } from '@/api/codeDrafts'

vi.mock('@/api/codeDrafts', () => ({ codeDraftRequest: vi.fn() }))
vi.mock('@/utils/feedback', () => ({ message: { warning: vi.fn() } }))
const request = vi.mocked(codeDraftRequest)
const PID = 'test-problem'
const KEY = 'pigeonoj.codeDraft.user.' + PID + '.cpp17'
let online = true
function mount(context: DraftContext | null = { context: 'problems' }, pid = PID) {
  const scope = effectScope()
  const code = ref('')
  const language = ref<ProblemLanguage>('cpp17')
  const draft = scope.run(() => useCodeDraft({ problemId: () => pid, cloud: () => context, code, language }))!
  draft.restore(['cpp17', 'php8.3'])
  return { scope, code, language, draft }
}
async function settle() { await nextTick(); await Promise.resolve(); await nextTick() }
beforeEach(() => {
  vi.useFakeTimers()
  localStorage.clear()
  sessionStorage.clear()
  setActivePinia(createPinia())
  const user = useUserStore()
  user.user = { id: 'user' } as User
  user.token = 'token'
  localStorage.setItem('pigeonoj.token', 'token')
  online = true
  vi.spyOn(navigator, 'onLine', 'get').mockImplementation(() => online)
  request.mockReset()
  vi.mocked(message.warning).mockClear()
})
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks() })

it('restores cloud over stale existing local data and does not write back', async () => {
  localStorage.setItem(KEY, 'old local')
  request.mockResolvedValue({ code: 'another browser', updated_at: '' })
  const tab = mount()
  await settle()
  expect(tab.code.value).toBe('another browser')
  await vi.advanceTimersByTimeAsync(12000)
  expect(request).toHaveBeenCalledTimes(1)
  tab.scope.stop()
})

it('lazy uploads existing local draft only for a missing cloud draft', async () => {
  localStorage.setItem(KEY, 'legacy')
  request.mockImplementation(async (_p, _l, _c, _t, code) => code === undefined ? null : ({ code, updated_at: '' }))
  const tab = mount({ context: 'team-sets', team_id: 'team', set_id: 'set' })
  await settle()
  expect(tab.code.value).toBe('legacy')
  await vi.advanceTimersByTimeAsync(2100)
  expect(request.mock.calls[1]).toEqual([PID, 'cpp17', { context: 'team-sets', team_id: 'team', set_id: 'set' }, 'token', 'legacy', true])
  tab.scope.stop()
})

it('keeps newly typed code while an older GET resolves; coalesces saves', async () => {
  let resolve!: (value: { code: string; updated_at: string }) => void
  request.mockImplementationOnce(() => new Promise(r => { resolve = r }))
  request.mockImplementation(async (_p, _l, _c, _t, code) => ({ code: code ?? '', updated_at: '' }))
  const tab = mount()
  await settle()
  tab.code.value = 'first edit'
  resolve({ code: 'cloud', updated_at: '' })
  await settle()
  expect(tab.code.value).toBe('first edit')
  await vi.advanceTimersByTimeAsync(500)
  tab.code.value = 'new edit'
  await vi.advanceTimersByTimeAsync(2500)
  expect(request).toHaveBeenCalledTimes(2)
  expect(request.mock.calls[1]?.[4]).toBe('new edit')
  tab.scope.stop()
})

it('recovers genuine offline changes after reconnect without reading stale cloud', async () => {
  request.mockImplementation(async (_p, _l, _c, _t, code) => ({ code: code ?? 'old cloud', updated_at: '' }))
  online = false
  const tab = mount()
  await settle()
  tab.code.value = 'offline'
  await vi.advanceTimersByTimeAsync(3000)
  expect(request).not.toHaveBeenCalled()
  expect(localStorage.getItem(KEY)).toBe('offline')
  online = true
  window.dispatchEvent(new Event('online'))
  await vi.advanceTimersByTimeAsync(1)
  expect(request).toHaveBeenCalledTimes(1)
  expect(request.mock.calls[0]?.[4]).toBe('offline')
  tab.scope.stop()
})

it('does not sync virtual or anonymous contexts', async () => {
  const virtual = mount(null, 'sid.' + PID)
  await settle()
  virtual.code.value = 'virtual only'
  await vi.advanceTimersByTimeAsync(12000)
  expect(request).not.toHaveBeenCalled()
  virtual.scope.stop()
  useUserStore().user = null
  const guest = mount()
  await settle()
  guest.code.value = 'guest'
  await vi.advanceTimersByTimeAsync(12000)
  expect(request).not.toHaveBeenCalled()
  guest.scope.stop()
})

it('captures language and session; queued old identity cannot use new token', async () => {
  request.mockImplementation(async (_p, _l, _c, _t, code) => code === undefined ? null : ({ code, updated_at: '' }))
  const tab = mount({ context: 'contests', contest_id: 'contest' })
  await settle()
  tab.code.value = 'cpp'
  tab.language.value = 'php8.3'
  await settle()
  tab.code.value = 'php'
  const store = useUserStore()
  store.user = { id: 'other' } as User
  store.token = 'new'
  localStorage.setItem('pigeonoj.token', 'new')
  await vi.advanceTimersByTimeAsync(12000)
  expect(request.mock.calls.every(call => call[4] === undefined)).toBe(true)
  expect(localStorage.getItem(KEY)).toBe('cpp')
  expect(localStorage.getItem('pigeonoj.codeDraft.user.' + PID + '.php8.3')).toBe('php')
  tab.scope.stop()
})

it('conditional legacy migration accepts a concurrent browser winner without overwriting it', async () => {
  localStorage.setItem(KEY, 'legacy')
  request.mockResolvedValueOnce(null).mockResolvedValueOnce({ code: 'winner', updated_at: '' })
  const tab = mount()
  await settle()
  await vi.advanceTimersByTimeAsync(2100)
  expect(request.mock.calls[1]?.[5]).toBe(true)
  expect(tab.code.value).toBe('winner')
  expect(request).toHaveBeenCalledTimes(2)
  tab.scope.stop()
})

it('serializes overlapping writes for a key and sends only the newest pending code', async () => {
  let finish!: (value: { code: string; updated_at: string }) => void
  request.mockResolvedValueOnce(null)
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    .mockImplementation(async (_p, _l, _c, _t, code) => ({ code: code ?? '', updated_at: '' }))
  const tab = mount(undefined, 'serial')
  await settle()
  tab.code.value = 'one'
  await vi.advanceTimersByTimeAsync(2400)
  expect(request).toHaveBeenCalledTimes(2)
  tab.code.value = 'two'
  await vi.advanceTimersByTimeAsync(500)
  tab.code.value = 'three'
  await vi.advanceTimersByTimeAsync(3000)
  expect(request).toHaveBeenCalledTimes(2)
  finish({ code: 'one', updated_at: '' })
  await vi.advanceTimersByTimeAsync(2100)
  expect(request.mock.calls.map(call => call[4])).toEqual([undefined, 'one', 'three'])
  tab.scope.stop()
})

it('stops retrying a hard failure and retains the unsent local code', async () => {
  request.mockResolvedValueOnce(null).mockRejectedValue(new ApiError(422, 'quota', 422))
  const tab = mount(undefined, 'quota')
  await settle()
  tab.code.value = 'new code'
  await vi.advanceTimersByTimeAsync(60000)
  expect(request).toHaveBeenCalledTimes(2)
  expect(localStorage.getItem('pigeonoj.codeDraft.user.quota.cpp17')).toBe('new code')
  expect(Object.entries(localStorage).some(([key,value]) =>
    key.includes('codeDraftBranch.user.quota.cpp17.') && JSON.parse(value).cloudPending)).toBe(true)
  tab.scope.stop()
})

it('keeps a ten-second maximum cloud delay under uninterrupted typing', async () => {
  request.mockImplementation(async (_p, _l, _c, _t, code) => code === undefined ? null : ({ code, updated_at: '' }))
  const tab = mount(undefined, 'typing')
  await settle()
  for (let i = 0; i < 36; i++) {
    tab.code.value = String(i)
    await vi.advanceTimersByTimeAsync(300)
  }
  expect(request.mock.calls.some(call => call[4] !== undefined)).toBe(true)
  await vi.advanceTimersByTimeAsync(2600)
  expect(request.mock.calls.at(-1)?.[4]).toBe('35')
  tab.scope.stop()
})

it('restores a stored different language without fetching or importing the initial language', async () => {
  localStorage.setItem('pigeonoj.codeDraftMeta.user.lang', JSON.stringify({ language: 'php8.3', updatedAt: 1 }))
  request.mockResolvedValue({ code: '<?php echo 1;', updated_at: '' })
  const tab = mount(undefined, 'lang')
  await settle()
  expect(tab.language.value).toBe('php8.3')
  expect(tab.code.value).toBe('<?php echo 1;')
  await vi.advanceTimersByTimeAsync(3000)
  expect(request.mock.calls.map(call => call[1])).toEqual(['php8.3'])
  tab.scope.stop()
})

it('warns once when offline storage cannot save any copy', async () => {
  const tab = mount(undefined, 'blocked-storage')
  await settle()
  online = false
  const original = Storage.prototype.setItem
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key, value) {
    if (this === localStorage && key.includes('blocked-storage')) throw new DOMException('quota', 'QuotaExceededError')
    original.call(this, key, value)
  })
  tab.code.value = 'unsaved A'
  await vi.advanceTimersByTimeAsync(450)
  tab.code.value = 'unsaved B'
  await vi.advanceTimersByTimeAsync(450)
  expect(message.warning).toHaveBeenCalledTimes(1)
  expect(tab.code.value).toBe('unsaved B')
  expect(localStorage.getItem('pigeonoj.codeDraft.user.blocked-storage.cpp17')).toBeNull()
  // Leave no old in-memory queue in the test process.
  localStorage.setItem('pigeonoj.token', 'different')
  online = true
  window.dispatchEvent(new Event('online'))
  tab.scope.stop()
})

it('recovers raw-only unsent edit using a small durable marker after reload', async () => {
  const pid = 'raw-fallback'
  const key = 'pigeonoj.codeDraft.user.' + pid + '.cpp17'
  request.mockImplementation(async (_p, _l, _c, _t, code) => ({ code: code ?? 'old cloud', updated_at: '' }))
  online = false
  const original = Storage.prototype.setItem
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, k, value) {
    if (this === localStorage && k.startsWith('pigeonoj.codeDraftBranch.user.raw-fallback.')) {
      throw new DOMException('quota', 'QuotaExceededError')
    }
    original.call(this, k, value)
  })
  const first = mount(undefined, pid)
  await settle()
  first.code.value = 'offline raw'
  await vi.advanceTimersByTimeAsync(500)
  expect(localStorage.getItem(key)).toBe('offline raw')
  expect(localStorage.getItem(key + '.cloudPending')).not.toBeNull()
  expect(message.warning).not.toHaveBeenCalled()
  first.scope.stop()
  localStorage.setItem('pigeonoj.token', 'different')
  online = true
  window.dispatchEvent(new Event('online'))
  useUserStore().token = 'different'
  sessionStorage.clear()
  const reopened = mount(undefined, pid)
  await settle()
  expect(reopened.code.value).toBe('offline raw')
  await vi.advanceTimersByTimeAsync(2100)
  expect(request.mock.calls.map(call => call[4])).toEqual(['offline raw'])
  expect(localStorage.getItem(key + '.cloudPending')).toBeNull()
  reopened.scope.stop()
})
