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
vi.mock('@/layout/LocaleMenu.vue', () => ({ default: { template: '<button aria-label="Language" />' } }))
vi.mock('@/layout/ThemeToggle.vue', () => ({ default: { template: '<div />' } }))

vi.mock('@/layout/CommandPalette.vue', () => ({
  default: {
    props: ['items', 'open'],
    setup(props: { open: boolean; items: Array<{ key: string; run: () => void }> }) {
      return () =>
        h(
          'div',
          { 'data-palette': String(props.open) },
          props.items.map((item) =>
            h('button', { 'data-command': item.key, onClick: () => item.run() }),
          ),
        )
    },
  },
}))

vi.mock('@/components/ui/tooltip', () => ({ TooltipHint: { template: '<div><slot /></div>' } }))

vi.mock('@/stores/app', () => ({
  useAppStore: () => ({ siteConfig: { icp: '', logo: '' }, siteName: 'PigeonOJ' }),
}))
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ isAdmin: true, isLoggedIn: true, user: null }),
}))

import AppLayout from './AppLayout.vue'

function findEntry(drawer: HTMLElement, label: string) {
  return Array.from(drawer.querySelectorAll<HTMLButtonElement>('nav button')).find(
    (entry) => entry.textContent === label,
  )
}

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
  const trigger = host.querySelector<HTMLButtonElement>('button[aria-label="app.expandRail"]')!
  return {
    host,
    trigger,
    async openNav() {
      trigger.click()
      await vi.waitFor(() =>
        expect(document.querySelector('[data-slot="sheet-content"] nav')).not.toBeNull(),
      )
      return document.querySelector<HTMLElement>('[data-slot="sheet-content"]')!
    },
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

  it('按需从左侧打开单个抽屉，忽略旧的常驻侧栏设置，重复选择当前页也会收起', async () => {
    sessionStorage.setItem('pigeonoj.console-rail-collapsed', 'false')
    const view = mountLayout()
    try {
      const main = view.host.querySelector('main')
      expect(view.trigger.getAttribute('aria-expanded')).toBe('false')
      expect(document.querySelector('[data-slot="sheet-content"] nav')).toBeNull()
      const drawer = await view.openNav()
      expect(drawer.dataset.side).toBe('left')
      const entries = drawer.querySelectorAll<HTMLButtonElement>('nav button')
      expect(Array.from(entries, (entry) => entry.textContent)).toEqual([
        'nav.home',
        'nav.problems',
        'nav.problemSets',
        'nav.contests',
        'nav.teams',
        'nav.plaza',
      ])
      expect(drawer.querySelector('nav h2')).toBeNull()
      expect(drawer.textContent).not.toContain('app.searchMenu')
      entries[0].click()
      await nextTick()
      expect(view.trigger.getAttribute('aria-expanded')).toBe('false')
      expect(view.host.querySelector('main')).toBe(main)
    } finally {
      view.unmount()
    }
  })

  it('renders the compact rail with accessible icons; selecting one navigates directly', async () => {
    currentPath = '/problem-sets/list'
    const view = mountLayout()
    try {
      const rail = view.host.querySelector('[data-icon-rail]')!
      expect(rail.classList.contains('lg:flex')).toBe(true)
      expect(rail.querySelector('[data-rail-scroll]')?.classList.contains('scrollbar-none')).toBe(
        true,
      )
      const entries = Array.from(rail.querySelectorAll<HTMLButtonElement>('nav button'))
      expect(entries.map((entry) => entry.getAttribute('aria-label'))).toEqual([
        'nav.home',
        'nav.problems',
        'nav.problemSets',
        'nav.contests',
        'nav.teams',
        'nav.plaza',
      ])
      expect(entries[2].getAttribute('aria-current')).toBe('page')
      expect(entries.every((entry) => entry.querySelector('[aria-hidden="true"]') !== null)).toBe(
        true,
      )
      entries[1].click()
      expect(push).toHaveBeenLastCalledWith('/problems/list')
      expect(view.trigger.getAttribute('aria-expanded')).toBe('false')
      const drawer = await view.openNav()
      expect(findEntry(drawer, 'nav.problemSets')).toBeDefined()
      expect(view.host.querySelector('[data-icon-rail]')).toBe(rail)
    } finally {
      view.unmount()
    }
  })

  it('Ctrl+K 收起抽屉并打开命令面板', async () => {
    const view = mountLayout()
    const shortcut = () =>
      window.dispatchEvent(new KeyboardEvent('keydown', { ctrlKey: true, key: 'k' }))
    try {
      await view.openNav()
      shortcut()
      await nextTick()
      expect(view.trigger.getAttribute('aria-expanded')).toBe('false')
      expect(view.host.querySelector('[data-palette="true"]')).not.toBeNull()
    } finally {
      view.unmount()
    }
  })

  it('前台菜单和命令面板直达规范列表页', async () => {
    const { host, unmount, openNav } = mountLayout()
    const drawer = await openNav()

    // 组织入口只在左下角账户菜单，不进侧栏与命令面板
    expect(drawer.textContent).not.toContain('nav.orgs')
    expect(host.querySelector('[data-command="/orgs"]')).toBeNull()

    findEntry(drawer, 'nav.teams')!.click()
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

  it('shows a secure repository link next to the language button only on the front site', () => {
    const front = mountLayout()
    try {
      const link = front.host.querySelector<HTMLAnchorElement>('header a[aria-label="GitHub"]')!
      expect(link.getAttribute('href')).toBe('https://github.com/UtroYAKQ/PigeonOJ')
      expect(link.target).toBe('_blank')
      expect(link.rel.split(' ')).toEqual(expect.arrayContaining(['noopener', 'noreferrer']))
      expect(link.parentElement?.nextElementSibling?.getAttribute('aria-label')).toBe('Language')
      expect(link.textContent?.trim()).toBe('')
    } finally {
      front.unmount()
    }
    currentPath = '/admin/users'
    const admin = mountLayout()
    try {
      expect(admin.host.querySelector('header a[aria-label="GitHub"]')).toBeNull()
    } finally {
      admin.unmount()
    }
  })

  it('后台侧栏显示系统通知和虚拟参赛', async () => {
    const front = mountLayout()
    expect(findEntry(await front.openNav(), 'inbox.system')).toBeUndefined()
    front.unmount()
    currentPath = '/admin/users'
    const admin = mountLayout()
    const drawer = await admin.openNav()
    expect(drawer.querySelector('nav h2')?.textContent).toBe('app.groupContent')
    expect(findEntry(drawer, 'contests.virtual.title')).toBeDefined()
    findEntry(drawer, 'inbox.system')!.click()
    expect(push).toHaveBeenCalledWith('/admin/announcements')
    admin.unmount()
  })

  it('进入个人中心区保持前台导航，不再切换独立侧栏', async () => {
    currentPath = '/user/profile'
    const { openNav, unmount } = mountLayout()
    const drawer = await openNav()

    expect(findEntry(drawer, 'nav.problems')).toBeDefined()
    expect(findEntry(drawer, 'user.profile')).toBeUndefined()

    unmount()
  })
})
