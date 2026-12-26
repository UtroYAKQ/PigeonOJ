import { createApp, defineComponent, h, nextTick } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const push = vi.fn()

let currentPath = '/'

vi.mock('vue-router', () => ({
  useRoute: () => ({
    path: currentPath,
    fullPath: currentPath,
    meta: {},
    params: {},
    query: {},
    matched: [],
  }),
  useRouter: () => ({ push }),
}))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))

vi.mock('@/components/common/OverflowText.vue', () => ({
  default: { props: ['text'], template: '<span>{{ text }}</span>' },
}))

vi.mock('@/api/inbox', () => ({ inbox: { counts: vi.fn() } }))
vi.mock('@/layout/icons', () => ({ resolveIcon: () => null }))
vi.mock('@/layout/LocaleMenu.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/layout/ThemeToggle.vue', () => ({ default: { template: '<div />' } }))

vi.mock('@/layout/AppSidebar.vue', () => ({
  default: {
    props: ['groups', 'area', 'active', 'mobile'],
    emits: ['select', 'close', 'back'],
    setup(
      props: { groups: Array<{ items: Array<{ key: string; label: string }> }> },
      { emit }: { emit: (event: string, ...args: unknown[]) => void },
    ) {
      return () =>
        h(
          'div',
          props.groups.flatMap((group) =>
            group.items.map((item) =>
              h(
                'button',
                { 'data-nav': item.key, onClick: () => emit('select', item.key) },
                item.label,
              ),
            ),
          ),
        )
    },
  },
}))

vi.mock('@/layout/CommandPalette.vue', () => ({
  default: {
    props: ['items', 'open'],
    setup(props: { items: Array<{ key: string; run: () => void }> }) {
      return () =>
        h(
          'div',
          props.items.map((item) =>
            h('button', { 'data-command': item.key, onClick: () => item.run() }),
          ),
        )
    },
  },
}))

vi.mock('@/components/ui/sheet', () => ({
  Sheet: { template: '<div><slot /></div>' },
  SheetContent: { template: '<div><slot /></div>' },
  SheetDescription: { template: '<span />' },
  SheetTitle: { template: '<span />' },
}))
vi.mock('@/components/ui/tooltip', () => ({ TooltipHint: { template: '<div><slot /></div>' } }))

vi.mock('@/stores/app', () => ({
  useAppStore: () => ({ siteConfig: { icp: '' }, siteName: 'PigeonOJ' }),
}))
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ isAdmin: true, isLoggedIn: true, user: null }),
}))

import AppLayout from './AppLayout.vue'

function mountLayout() {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(AppLayout)
  app.component('RouterLink', { template: '<a><slot /></a>' })
  app.component(
    'router-view',
    defineComponent({
      setup(_props: Record<string, never>, { slots }) {
        return () => h('div', slots.default?.({ Component: null, route: { meta: {} } }))
      },
    }),
  )
  app.mount(host)
  return {
    host,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('AppLayout', () => {
  beforeEach(() => {
    push.mockClear()
    currentPath = '/'
    sessionStorage.clear()
    localStorage.clear()
  })

  it('keeps rail preference in this tab across reload, ignoring shared storage', async () => {
    const key = 'pigeonoj.console-rail-collapsed'
    const match = vi
      .spyOn(window, 'matchMedia')
      .mockReturnValue({ matches: true } as MediaQueryList)
    localStorage.setItem(key, 'true')
    let view = mountLayout()
    try {
      expect(view.host.querySelector('aside')?.classList.contains('w-64')).toBe(true)
      view.host.querySelector<HTMLButtonElement>('button[aria-label="app.collapseRail"]')!.click()
      await nextTick()
      expect(sessionStorage.getItem(key)).toBe('true')
      expect(view.host.querySelector('aside')?.classList.contains('w-0')).toBe(true)
      view.unmount()
      view = mountLayout()
      await nextTick()
      expect(view.host.querySelector('aside')?.classList.contains('w-0')).toBe(true)
      localStorage.setItem(key, 'false')
      window.dispatchEvent(
        new StorageEvent('storage', { key, newValue: 'false', storageArea: localStorage }),
      )
      await nextTick()
      expect(view.host.querySelector('aside')?.classList.contains('w-0')).toBe(true)
      view.unmount()
      sessionStorage.clear()
      view = mountLayout()
      expect(view.host.querySelector('aside')?.classList.contains('w-64')).toBe(true)
    } finally {
      view.unmount()
      match.mockRestore()
    }
  })

  it('前台菜单和命令面板直达规范列表页', async () => {
    const { host, unmount } = mountLayout()
    await nextTick()

    // 组织入口只在左下角账户菜单，不进侧栏与命令面板
    expect(host.querySelector('[data-nav="/orgs"]')).toBeNull()
    expect(host.querySelector('[data-command="/orgs"]')).toBeNull()

    host.querySelector<HTMLButtonElement>('[data-nav="/teams"]')?.click()
    expect(push).toHaveBeenCalledWith('/teams/mine')

    host.querySelector<HTMLButtonElement>('[data-command="/teams"]')?.click()
    expect(push).toHaveBeenLastCalledWith('/teams/mine')

    host.querySelector<HTMLButtonElement>('[data-command="/problems"]')?.click()
    expect(push).toHaveBeenLastCalledWith('/problems/list')

    unmount()
  })

  it.each([
    ['/problems/list', 'nav.problems'],
    ['/problem-sets/list', 'nav.problemSets'],
    ['/contests/list', 'nav.contests'],
    ['/teams/mine', 'nav.teams'],
    ['/plaza', 'nav.plaza'],
  ])('显示前台一级导航面包屑 (%s)', async (path, label) => {
    currentPath = path
    const { host, unmount } = mountLayout()
    try {
      await nextTick()
      const crumb = host.querySelector('nav[aria-label="breadcrumb.navigation"]')
      expect(crumb).not.toBeNull()
      expect(crumb?.classList.contains('lg:hidden')).toBe(false)
      expect(crumb?.querySelector('[aria-current="page"]')?.textContent).toBe(label)
    } finally {
      unmount()
    }
  })

  it('后台侧栏显示系统通知和虚拟参赛', async () => {
    const front = mountLayout()
    expect(front.host.querySelector('[data-nav="/admin/announcements"]')).toBeNull()
    front.unmount()
    currentPath = '/admin/users'
    const admin = mountLayout()
    await nextTick()
    expect(admin.host.querySelector('[data-nav="/admin/announcements"]')?.textContent).toBe(
      'inbox.system',
    )
    expect(admin.host.querySelector('[data-nav="/admin/virtual-sessions"]')?.textContent).toBe(
      'contests.virtual.title',
    )
    admin.host.querySelector<HTMLButtonElement>('[data-nav="/admin/announcements"]')?.click()
    expect(push).toHaveBeenCalledWith('/admin/announcements')
    admin.unmount()
  })

  it('进入个人中心区保持前台导航，不再切换独立侧栏', async () => {
    currentPath = '/user/profile'
    const { host, unmount } = mountLayout()
    await nextTick()

    expect(host.querySelector('[data-nav="/problems"]')).not.toBeNull()
    expect(host.querySelector('[data-nav="/user/profile"]')).toBeNull()

    unmount()
  })
})
