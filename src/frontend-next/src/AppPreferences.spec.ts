import { createPinia } from 'pinia'
import { createApp, nextTick, reactive } from 'vue'
import { beforeEach, expect, it, vi } from 'vitest'
import { useAppStore, THEME_SYNC_STORAGE_KEY } from '@/stores/app'
import { i18n, LOCALE_STORAGE_KEY, restoreLocale } from '@/i18n'
import App from './App.vue'

const session = reactive({
  initialized: true,
  isLoggedIn: true,
  user: { id: 'user-a', theme: 'light' } as { id: string; theme: string } | null,
})
vi.mock('@/stores/user', () => ({ useUserStore: () => session }))
vi.mock('@/router', () => ({ refreshDocumentTitle: vi.fn() }))
vi.mock('@/api/site', () => ({ fetchSiteConfig: vi.fn(async () => ({ default_theme: 'light' })) }))
vi.mock('@/components/feedback/ConfirmDialogHost.vue', () => ({ default: { template: '<div/>' } }))
vi.mock('@/components/ui/sonner', () => ({ Toaster: { template: '<div/>' } }))
vi.mock('@/components/ui/tooltip', () => ({ TooltipProvider: { template: '<div><slot/></div>' } }))

async function mount() {
  const host = document.createElement('div')
  document.body.append(host)
  const pinia = createPinia()
  const store = useAppStore(pinia)
  const app = createApp(App).use(pinia)
  app.component('RouterView', { template: '<div/>' })
  app.mount(host)
  await nextTick()
  return {
    store,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}
function storage(key: string, value: string, eventValue = value) {
  localStorage.setItem(key, value)
  window.dispatchEvent(
    new StorageEvent('storage', { key, newValue: eventValue, storageArea: localStorage }),
  )
}
beforeEach(async () => {
  localStorage.clear()
  session.initialized = true
  session.isLoggedIn = true
  session.user = { id: 'user-a', theme: 'light' }
  await restoreLocale()
})
it('applies shared confirmed theme only for the current account, never rebroadcasting', async () => {
  const { store, unmount } = await mount()
  try {
    store.setTheme('light', 'user-a')
    const write = vi.spyOn(Storage.prototype, 'setItem')
    try {
      storage(THEME_SYNC_STORAGE_KEY, JSON.stringify({ owner: 'user-b', mode: 'dark' }))
      expect(store.themeMode).toBe('light')
      expect(session.user?.theme).toBe('light')
      storage(THEME_SYNC_STORAGE_KEY, JSON.stringify({ owner: null, mode: 'dark' }))
      expect(store.themeMode).toBe('light')
      storage(
        THEME_SYNC_STORAGE_KEY,
        JSON.stringify({ owner: 'user-a', mode: 'dark' }),
        JSON.stringify({ owner: 'user-b', mode: 'light' }),
      )
      expect(store.themeMode).toBe('dark')
      expect(session.user?.theme).toBe('dark')
      expect(document.documentElement.classList.contains('dark')).toBe(true)
      expect(write).toHaveBeenCalledTimes(3)
      session.user = null
      storage(THEME_SYNC_STORAGE_KEY, JSON.stringify({ owner: 'user-a', mode: 'light' }))
      expect(store.themeMode).toBe('dark')
    } finally {
      write.mockRestore()
    }
  } finally {
    unmount()
  }
})
it('preserves anonymous preferences independently from account themes', async () => {
  const { store, unmount } = await mount()
  try {
    session.isLoggedIn = false
    session.user = null
    store.setTheme('light')
    store.setTheme('dark', 'user-a')
    store.restoreAnonymousTheme()
    expect(store.themeMode).toBe('light')
    storage(THEME_SYNC_STORAGE_KEY, JSON.stringify({ owner: null, mode: 'dark' }))
    expect(store.themeMode).toBe('dark')
  } finally {
    unmount()
  }
})
it('processes the language storage event through the loaded dictionary with no re-write', async () => {
  const { unmount } = await mount()
  const write = vi.spyOn(Storage.prototype, 'setItem')
  try {
    storage(LOCALE_STORAGE_KEY, 'en-US')
    await vi.waitFor(() => expect(i18n.global.locale.value).toBe('en-US'))
    expect(i18n.global.availableLocales).toContain('en-US')
    expect(document.documentElement.lang).toBe('en-US')
    expect(write).toHaveBeenCalledTimes(1)
  } finally {
    write.mockRestore()
    unmount()
  }
})

it('rejects delayed and unversioned account responses without overwriting a newer confirmed theme', async () => {
  const { store, unmount } = await mount()
  try {
    const newer = '2026-12-26T05:18:10.123456+00:00'
    const older = '2026-12-26T05:18:10.123123Z'
    storage(
      THEME_SYNC_STORAGE_KEY,
      JSON.stringify({ owner: 'user-a', mode: 'dark', updatedAt: newer }),
    )
    expect(store.themeMode).toBe('dark')
    const before = localStorage.getItem(THEME_SYNC_STORAGE_KEY)
    const write = vi.spyOn(Storage.prototype, 'setItem')
    try {
      expect(store.setTheme('light', 'user-a', older)).toBe('dark')
      expect(store.setTheme('light', 'user-a')).toBe('dark')
      expect(store.themeMode).toBe('dark')
      expect(localStorage.getItem(THEME_SYNC_STORAGE_KEY)).toBe(before)
      expect(write).not.toHaveBeenCalled()
    } finally {
      write.mockRestore()
    }
    storage(
      THEME_SYNC_STORAGE_KEY,
      JSON.stringify({ owner: 'user-a', mode: 'light', updatedAt: older }),
    )
    expect(store.themeMode).toBe('dark')
    expect(session.user?.theme).toBe('dark')
    expect(store.setTheme('light', 'user-a', '2026-12-26T05:18:11Z')).toBe('light')
    expect(store.themeMode).toBe('light')
  } finally {
    unmount()
  }
})
