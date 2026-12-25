import { createPinia, setActivePinia } from 'pinia'
import { createApp, nextTick } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import ThemeToggle from './ThemeToggle.vue'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'
import type { User } from '@/types'

const { getMe, updateMe, login, logout, error, fetchSiteConfig } = vi.hoisted(() => ({
  getMe: vi.fn(),
  updateMe: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
  error: vi.fn(),
  fetchSiteConfig: vi.fn(),
}))

vi.mock('@/api/http', () => ({
  TOKEN_STORAGE_KEY: 'pigeonoj.token',
  apiRequest: getMe,
  request: updateMe,
}))
vi.mock('@/api/auth', () => ({ login, logout }))
vi.mock('@/api/site', () => ({ fetchSiteConfig }))
vi.mock('@/utils/feedback', () => ({ message: { error } }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/components/ui/button', () => ({ Button: { template: '<button><slot /></button>' } }))
vi.mock('@/components/ui/tooltip', () => ({ TooltipHint: { template: '<div><slot /></div>' } }))

const THEME_KEY = 'pigeonoj.theme'
const TOKEN_KEY = 'pigeonoj.token'
const user = (id: string, theme: 'light' | 'dark'): User => ({ id, theme } as User)
let unmount: (() => void) | undefined

function reload() {
  unmount?.()
  unmount = undefined
  const pinia = createPinia()
  setActivePinia(pinia)
  return { pinia, appStore: useAppStore(), userStore: useUserStore() }
}

function renderToggle(pinia: ReturnType<typeof createPinia>) {
  const root = document.createElement('div')
  document.body.appendChild(root)
  const app = createApp(ThemeToggle).use(pinia)
  app.mount(root)
  unmount = () => {
    app.unmount()
    root.remove()
  }
  return root.querySelector('button')!
}

async function flush() {
  await new Promise<void>((resolve) => setTimeout(resolve, 0))
  await nextTick()
}

beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
  document.documentElement.classList.remove('dark')
  fetchSiteConfig.mockResolvedValue({ default_theme: 'light' })
})

afterEach(() => {
  unmount?.()
  unmount = undefined
})

describe('ThemeToggle', () => {
  it('persists anonymous preferences locally across reload', async () => {
    let session = reload()
    await session.userStore.init()
    renderToggle(session.pinia).click()
    expect(session.appStore.themeMode).toBe('dark')
    expect(localStorage.getItem(THEME_KEY)).toBe('dark')
    expect(updateMe).not.toHaveBeenCalled()

    session = reload()
    await Promise.all([session.userStore.init(), session.appStore.loadSiteConfig()])
    expect(session.appStore.themeMode).toBe('dark')
    expect(document.documentElement.classList.contains('dark')).toBe(true)
  })

  it('saves authenticated preferences and keeps them after reload', async () => {
    localStorage.setItem(TOKEN_KEY, 'token-a')
    let persisted = user('a', 'light')
    getMe.mockImplementation(async () => persisted)
    updateMe.mockImplementation(async (_path, options) => {
      persisted = user('a', options.body.theme)
      return persisted
    })
    let session = reload()
    await session.userStore.init()
    renderToggle(session.pinia).click()
    await flush()

    expect(updateMe).toHaveBeenCalledExactlyOnceWith('/users/me', {
      method: 'PUT',
      body: { theme: 'dark' },
      headers: { Authorization: 'Bearer token-a' },
    })
    expect(session.appStore.themeMode).toBe('dark')
    expect(session.userStore.user?.theme).toBe('dark')
    expect(localStorage.getItem(THEME_KEY)).toBe('dark')

    session = reload()
    await Promise.all([session.userStore.init(), session.appStore.loadSiteConfig()])
    expect(session.appStore.themeMode).toBe('dark')
    expect(document.documentElement.classList.contains('dark')).toBe(true)
  })

  it('leaves the previous theme unchanged and allows retry if saving fails', async () => {
    localStorage.setItem(TOKEN_KEY, 'token-a')
    getMe.mockResolvedValue(user('a', 'light'))
    updateMe.mockRejectedValue(new Error('save failed'))
    const session = reload()
    await session.userStore.init()
    const button = renderToggle(session.pinia)
    button.click()
    await flush()
    expect(error).toHaveBeenCalledWith('save failed')
    expect(session.appStore.themeMode).toBe('light')
    expect(localStorage.getItem(THEME_KEY)).toBe('light')
    expect(button.disabled).toBe(false)
  })

  it('prevents duplicate requests while the theme is being saved', async () => {
    localStorage.setItem(TOKEN_KEY, 'token-a')
    getMe.mockResolvedValue(user('a', 'light'))
    let resolve!: (value: User) => void
    updateMe.mockReturnValue(new Promise<User>((done) => { resolve = done }))
    const session = reload()
    await session.userStore.init()
    const button = renderToggle(session.pinia)
    button.click()
    button.click()
    await nextTick()
    expect(button.disabled).toBe(true)
    expect(updateMe).toHaveBeenCalledTimes(1)
    expect(session.appStore.themeMode).toBe('light')
    resolve(user('a', 'dark'))
    await flush()
    expect(button.disabled).toBe(false)
    expect(session.appStore.themeMode).toBe('dark')
  })

  it('ignores a late save response after a switch to another account', async () => {
    localStorage.setItem(TOKEN_KEY, 'token-a')
    getMe.mockResolvedValue(user('a', 'light'))
    let resolve!: (value: User) => void
    updateMe.mockReturnValue(new Promise<User>((done) => { resolve = done }))
    login.mockResolvedValue({ token: 'token-b', user: user('b', 'light') })
    const session = reload()
    await session.userStore.init()
    renderToggle(session.pinia).click()
    await session.userStore.logout()
    await session.userStore.login('b@example.com', 'password')
    resolve(user('a', 'dark'))
    await flush()

    expect(session.userStore.user?.id).toBe('b')
    expect(session.appStore.themeMode).toBe('light')
    expect(localStorage.getItem(THEME_KEY)).toBe('light')
    expect(error).not.toHaveBeenCalled()
  })
})
