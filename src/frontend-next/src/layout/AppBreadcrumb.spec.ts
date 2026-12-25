import { createApp } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { describe, expect, it, vi } from 'vitest'
import AppBreadcrumb from './AppBreadcrumb.vue'
import type { NavigationCrumb } from '@/router/navigationCrumbs'

vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string) => key }),
}))
vi.mock('@/components/common/OverflowText.vue', () => ({
  default: { props: ['text'], template: '<span>{{ text }}</span>' },
}))
vi.mock('./BreadcrumbAncestors.vue', () => ({
  default: {
    props: ['items'],
    template:
      '<div data-menu><template v-for="item in items" :key="item.key"><router-link v-if="item.to" :to="item.to">{{ item.label }}</router-link><span v-else>{{ item.label }}</span></template></div>',
  },
}))

async function mountBreadcrumb(items: NavigationCrumb[]) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div />' } },
      { path: '/contests/list', component: { template: '<div />' } },
      { path: '/contests/c', component: { template: '<div />' } },
      { path: '/contests/c/problems/p', component: { template: '<div />' } },
    ],
  })
  await router.push('/contests/c/problems/p')
  const host = document.createElement('div')
  const app = createApp(AppBreadcrumb, { items }).use(router)
  app.mount(host)
  const compact = host.querySelector('[data-breadcrumb-layout="compact"]')!
  return { compact, cleanup: () => app.unmount() }
}

describe('compact breadcrumb', () => {
  it('includes every navigable ancestor in one menu, not a separate backward arrow', async () => {
    const { compact, cleanup } = await mountBreadcrumb([
      { key: '/contests', label: '比赛', to: '/contests/list' },
      { key: '/contests/c', label: '新年娱乐赛', to: '/contests/c?tab=problems' },
      { key: '/unavailable', label: '不可用上级' },
      { key: '/contests/c/problems/p', label: 'A. 算法组和新年的故事' },
    ])
    try {
      expect(
        [...compact.querySelectorAll('[data-menu] a')].map((a) => a.getAttribute('href')),
      ).toEqual(['/contests/list', '/contests/c?tab=problems'])
      expect(compact.querySelectorAll('a')).toHaveLength(2)
      expect(compact.querySelectorAll('svg.lucide-chevron-left')).toHaveLength(0)
      expect(compact.querySelectorAll('svg.lucide-chevron-right')).toHaveLength(1)
      expect(compact.querySelector('[aria-current="page"]')?.textContent).toBe(
        'A. 算法组和新年的故事',
      )
    } finally {
      cleanup()
    }
  })

  it('omits the menu and separator for a single current page', async () => {
    const { compact, cleanup } = await mountBreadcrumb([
      { key: '/contests/c/problems/p', label: '题目' },
    ])
    try {
      expect(compact.querySelector('[data-menu]')).toBeNull()
      expect(compact.querySelector('svg')).toBeNull()
      expect(compact.querySelector('[aria-current="page"]')?.textContent).toBe('题目')
    } finally {
      cleanup()
    }
  })
})
