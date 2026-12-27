import { createPinia } from 'pinia'
import { createApp, h, nextTick } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { expect, it, vi } from 'vitest'

import { getMyStats, getUserPublicProfile } from '@/api/users'
import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import AppLayout from '@/layout/AppLayout.vue'
import { useUserStore } from '@/stores/user'
import type { User, UserStats } from '@/types'
import UserCenterLayout from './UserCenterLayout.vue'
import UserHomeView from './UserHomeView.vue'

vi.mock('@/api/users', async (original) => ({
  ...(await original<typeof import('@/api/users')>()),
  getMyStats: vi.fn(),
  getUserPublicProfile: vi.fn(),
}))

vi.mock('@/components/ui/tooltip', async (original) => ({
  ...(await original<typeof import('@/components/ui/tooltip')>()),
  TooltipHint: { inheritAttrs: false, template: '<slot />' },
}))

// Keep the real app/cache shell, router, personal-center shell and charts.
vi.mock('@/layout/AppSidebar.vue', () => ({ default: { template: '<aside />' } }))
vi.mock('@/layout/CommandPalette.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/layout/LocaleMenu.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/layout/ThemeToggle.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/inbox/InboxLink.vue', () => ({ default: { template: '<div />' } }))

function makeUser(id: string): User {
  return {
    id, email: `${id}@example.invalid`, email_verified: true, nickname: id,
    avatar_url: null, signature: null, theme: 'light', editor_font_size: 14,
    editor_font_family: 'Geist Mono', editor_theme: 'default', status: 'active',
    last_login_at: null, created_at: '2026-12-25T00:00:00Z', updated_at: '2026-12-25T00:00:00Z',
    roles: ['user'],
  }
}

const zero: UserStats = {
  summary: {
    solved_problems: 0, total_submissions: 0, accepted_submissions: 0,
    pass_rate: 0, active_days: 0, bookmark_count: 0, contest_count: 0,
  },
  activity: [], tag_stats: [], language_stats: [],
}

const statsA: UserStats = {
  ...zero,
  summary: { ...zero.summary, solved_problems: 1, total_submissions: 1,
    accepted_submissions: 1, pass_rate: 100, active_days: 1 },
  tag_stats: [{ tag: '甲用户的私有标签', color: null, attempted: 1, solved: 1 }],
  language_stats: [{ language: 'Python', count: 1 }],
}

it('keeps same-account stats on refresh failure, but remounts the cache on identity change and never renders another account\'s stats', async () => {
  const storePinia = createPinia()
  const store = useUserStore(storePinia)
  store.user = makeUser('account-a')
  store.token = 'test-a'
  vi.mocked(getUserPublicProfile).mockImplementation(async (id) => ({
    id, nickname: id, avatar_url: null, signature: null, created_at: '2026-12-25T00:00:00Z',
    followers_count: 0, following_count: 0, is_following: false, is_followed_by: false, is_self: true,
  }))
  vi.mocked(getMyStats).mockResolvedValueOnce(statsA)
  vi.mocked(getMyStats).mockRejectedValueOnce(new Error('same-account refresh failed'))
  let resolveOld!: (value: UserStats) => void
  vi.mocked(getMyStats).mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve }))
  vi.mocked(getMyStats).mockRejectedValueOnce(new Error('new-account stats failed'))
  vi.mocked(getMyStats).mockResolvedValueOnce(zero)

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{
      path: '/',
      component: AppLayout,
      children: [
        { path: '', component: { template: '<div>front page</div>' } },
        { path: 'user', component: UserCenterLayout,
          children: [{ path: '', component: UserHomeView }] },
      ],
    }],
  })
  const scroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'scrollTo')
  Object.defineProperty(HTMLElement.prototype, 'scrollTo', { value: vi.fn(), configurable: true })
  await router.push('/user')
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({
    setup: () => () => h(TooltipProvider, null, { default: () => h(RouterView) }),
  }).use(i18n).use(router).use(storePinia)
  app.mount(host)
  try {
    await vi.waitFor(() => expect(host.textContent).toContain('甲用户的私有标签'))
    expect(host.textContent).not.toContain('普通用户')
    store.user = { ...makeUser('account-a'), roles: ['admin'] }
    await nextTick()
    expect(host.textContent).toContain('系统管理员')
    store.user = makeUser('account-a')
    await nextTick()
    await router.push('/')
    await router.push('/user')
    await vi.waitFor(() => expect(getMyStats).toHaveBeenCalledTimes(2))
    expect(host.textContent).toContain('甲用户的私有标签')
    expect(host.textContent).not.toContain('加载失败')

    await router.push('/')
    await router.push('/user')
    await vi.waitFor(() => expect(getMyStats).toHaveBeenCalledTimes(3))
    expect(host.textContent).toContain('甲用户的私有标签')
    store.user = makeUser('account-b')
    store.token = 'test-b'
    await nextTick()
    expect(host.textContent).not.toContain('甲用户的私有标签')
    resolveOld(statsA)
    await vi.waitFor(() => expect(host.textContent).toContain('加载失败，请稍后重试'))
    expect(host.querySelector('[data-slot="profile-stat-ring"]')).toBeNull()
    expect(host.textContent).not.toContain('甲用户的私有标签')

    await router.push('/')
    await router.push('/user')
    await vi.waitFor(() => expect(host.querySelectorAll('[data-slot="profile-stat-ring"]')).toHaveLength(2))
    expect(host.textContent).not.toContain('甲用户的私有标签')
    expect(host.textContent).not.toContain('加载失败')
  } finally {
    app.unmount()
    host.remove()
    if (scroll) Object.defineProperty(HTMLElement.prototype, 'scrollTo', scroll)
    else Reflect.deleteProperty(HTMLElement.prototype, 'scrollTo')
  }
})
