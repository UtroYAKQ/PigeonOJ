import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { bindTabSession, SessionChangedError, TOKEN_STORAGE_KEY } from '@/api/session'
import { useUserStore } from './user'
import type { User } from '@/types'

const { getMe, login, logout, updateMe, deleteMe, setTheme, restoreAnonymousTheme } = vi.hoisted(() => ({
  getMe: vi.fn(), login: vi.fn(), logout: vi.fn(), updateMe: vi.fn(), deleteMe: vi.fn(),
  setTheme: vi.fn(), restoreAnonymousTheme: vi.fn(),
}))
vi.mock('@/api/auth', () => ({ login, logout }))
vi.mock('@/api/users', () => ({ getMe, updateMe, deleteMe }))
vi.mock('@/stores/app', () => ({ useAppStore: () => ({ setTheme, restoreAnonymousTheme }) }))

const alice = { id: 'alice', theme: 'dark', updated_at: '2026-12-26T00:00:00.000001Z' } as User
const bob = { id: 'bob', theme: 'light', updated_at: '2026-12-26T00:00:00.000002Z' } as User
let dispose: (() => void) | undefined
const reload = vi.fn()

function pending<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: Error) => void
  const promise = new Promise<T>((ok, fail) => { resolve = ok; reject = fail })
  return { promise, resolve, reject }
}
function tab(token: string) {
  localStorage.setItem(TOKEN_STORAGE_KEY, token)
  setActivePinia(createPinia())
  const user = useUserStore()
  dispose = bindTabSession(user.token, reload)
  return user
}
function switchAccount() { localStorage.setItem(TOKEN_STORAGE_KEY, 'bob-token') }

beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
  getMe.mockResolvedValue(alice)
  setTheme.mockImplementation((mode) => mode)
})
afterEach(() => { dispose?.(); dispose = undefined })

it('a failed initialization from the old tab does not erase the new account', async () => {
  const request = pending<User>()
  getMe.mockReturnValue(request.promise)
  const user = tab('alice-token')
  const init = user.init()
  switchAccount()
  request.reject(new Error('old token invalid'))
  await init
  expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe('bob-token')
  expect(reload).toHaveBeenCalledTimes(1)
  expect(user.user).toBeNull()
})
it('a slow login result may not overwrite a completed login in another tab', async () => {
  const request = pending<{ token: string; user: User }>()
  login.mockReturnValue(request.promise)
  const user = tab('')
  const result = user.login('alice@example.test','password')
  switchAccount()
  request.resolve({ token: 'alice-token', user: alice })
  await expect(result).rejects.toBeInstanceOf(SessionChangedError)
  expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe('bob-token')
  expect(setTheme).not.toHaveBeenCalled()
})
it.each(['logout', 'deactivate'] as const)('%s completion never clears a replacement token', async (action) => {
  const request = pending<void>()
  logout.mockReturnValue(request.promise)
  deleteMe.mockReturnValue(request.promise)
  const user = tab('alice-token')
  await user.init()
  const result = action === 'logout' ? user.logout() : user.deactivate('password')
  switchAccount()
  request.resolve()
  await expect(result).rejects.toBeInstanceOf(SessionChangedError)
  expect(localStorage.getItem(TOKEN_STORAGE_KEY)).toBe('bob-token')
  expect(restoreAnonymousTheme).not.toHaveBeenCalled()
})
it('a stale profile update cannot overwrite a different account in this tab', async () => {
  const request = pending<User>()
  updateMe.mockReturnValue(request.promise)
  const user = tab('alice-token')
  await user.init()
  const old = user.updateProfile({ theme: 'light' })
  await user.logout()
  login.mockResolvedValue({ token: 'bob-token', user: bob })
  await user.login('bob@example.test','password')
  request.resolve(alice)
  await expect(old).rejects.toBeInstanceOf(SessionChangedError)
  expect(user.user?.id).toBe('bob')
  expect(user.token).toBe('bob-token')
  expect(setTheme).toHaveBeenLastCalledWith('light', 'bob', bob.updated_at)
  expect(reload).not.toHaveBeenCalled()
})
