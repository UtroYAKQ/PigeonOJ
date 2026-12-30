import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { describe, expect, it, vi } from 'vitest'
import { apiRequest } from '@/api/http'
import { TooltipProvider } from '@/components/ui/tooltip'
import zh from '@/i18n/locales/zh-CN'
import { useUserStore } from '@/stores/user'
import type { User } from '@/types'
import OrgTeamsPanel from '@/views/orgs/components/OrgTeamsPanel.vue'
import ProblemSetDetailView from './ProblemSetDetailView.vue'
import ProblemSetListView from './ProblemSetListView.vue'

vi.mock('@/api/http', () => ({ apiRequest: vi.fn(), TOKEN_STORAGE_KEY: 'test-token' }))
vi.mock('@/views/orgs/components/OrgSettingsPanel.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/teams/CreateTeamDialog.vue', () => ({ default: { render: () => null } }))

const set = {
  id: 's1', title: '示例题单', visibility: 'private', status: 'active', description: null,
  owner_id: 'u1', owner_name: null, item_count: 0, created_at: '2026-12-26T00:00:00Z',
  updated_at: '2026-12-26T00:00:00Z', items: [], items_total: 0, solved_count: 0, can_manage: true,
  page: 1, page_size: 20,
}
const team = {
  id: 't1', name: '示例团队', visibility: 'private', my_role: 'member',
  created_at: '2026-12-26T00:00:00Z', member_count: 2, avatar_url: null,
}
const page = (items: unknown[]) => ({ items, total: items.length, page: 1, page_size: 20 })
const badges = (host: HTMLElement) => Array.from(host.querySelectorAll('[data-slot=badge]'), (b) => b.textContent?.trim())

describe('browse pages omit internal access settings', () => {
  it.each([
    { kind: 'set-list', path: '/problem-sets/list', pattern: '/problem-sets/list', forbidden: true, source: false },
    { kind: 'set-detail', path: '/problem-sets/s1', pattern: '/problem-sets/:id', forbidden: true, source: false },
    { kind: 'team-set-detail', path: '/teams/t1/sets/s1', pattern: '/teams/:teamId/sets/:setId', forbidden: true, source: true },
    { kind: 'org-teams', path: '/orgs/o1', pattern: '/orgs/:orgId', forbidden: true, source: false },
    { kind: 'admin-org-teams', path: '/admin/orgs/o1', pattern: '/admin/orgs/:orgId', forbidden: false, source: false },
  ])('$kind', async (entry) => {
    vi.mocked(apiRequest).mockReset().mockImplementation(async (method, url) => {
      if (method !== 'GET') throw new Error('Unexpected mutation')
      if (url.startsWith('/orgs/o1/teams')) return page([team]) as never
      if (url.startsWith('/problem-sets/s1')) return set as never
      if (url.startsWith('/teams/t1/problem-sets/s1')) return {
        ...set, source_org_name: '来源组织示例', team_id: 't1', status: 'archived',
      } as never
      if (url.startsWith('/problem-sets')) return page([set]) as never
      return page([]) as never
    })
    const component = entry.kind === 'set-list' ? ProblemSetListView :
      entry.kind.endsWith('set-detail') ? ProblemSetDetailView : OrgTeamsPanel
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: entry.pattern, component }] })
    await router.push(entry.path)
    const pinia = createPinia()
    useUserStore(pinia).user = { id: 'u1', roles: ['admin'] } as User
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp({
      render: () => h(TooltipProvider, null, { default: () => entry.kind.endsWith('org-teams')
        ? h(OrgTeamsPanel, { orgId: 'o1', canManage: true, adminMode: entry.kind.startsWith('admin') })
        : h(component) }),
    }).use(router).use(pinia).use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh } }))
    app.mount(host)
    try {
      await vi.waitFor(() => expect(host.textContent).toContain(entry.kind.endsWith('org-teams') ? team.name : set.title))
      expect(badges(host).includes('私有')).toBe(!entry.forbidden)
      if (entry.source) {
        expect(badges(host)).toContain('来源：来源组织示例')
        expect(badges(host)).toContain('已下线')
      }
      if (entry.kind.endsWith('org-teams')) expect(badges(host)).toContain('成员')
    } finally {
      app.unmount()
      host.remove()
    }
  })
})


describe('team set arrangement entry', () => {
  it.each([
    { team: true, canManage: true, status: 'active', expected: 'enabled' },
    { team: true, canManage: true, status: 'archived', expected: 'disabled' },
    { team: true, canManage: false, status: 'active', expected: 'absent' },
    { team: false, canManage: true, status: 'active', expected: 'absent' },
  ])('respects context and authorization: $expected ($team, $canManage, $status)', async (entry) => {
    vi.mocked(apiRequest).mockReset().mockResolvedValue({ ...set, can_manage: entry.canManage, status: entry.status } as never)
    const router = createRouter({ history: createMemoryHistory(), routes: [
      { path: '/teams/:teamId/sets/:setId', component: ProblemSetDetailView },
      { path: '/teams/:teamId/sets/:setId/arrange', name: 'team-set-arrange', component: { template: '<div>Arrangement</div>' } },
      { path: '/problem-sets/:id', component: ProblemSetDetailView },
    ] })
    await router.push(entry.team ? '/teams/t1/sets/s1?tab=problems' : '/problem-sets/s1')
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp({ render: () => h(TooltipProvider, null, { default: () => h(ProblemSetDetailView) }) })
      .use(router).use(createPinia()).use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh } }))
    app.mount(host)
    try {
      await vi.waitFor(() => expect(host.textContent).toContain(set.title))
      const arrange = Array.from(host.querySelectorAll('button')).find(button => button.textContent?.trim() === zh.problemSets.detail.arrangeTitle)
      if (entry.expected === 'absent') {
        expect(arrange).toBeUndefined()
      } else {
        expect(arrange?.disabled).toBe(entry.expected === 'disabled')
        if (entry.expected === 'enabled') {
          arrange!.click()
          await vi.waitFor(() => expect(router.currentRoute.value.fullPath).toBe('/teams/t1/sets/s1/arrange'))
        }
      }
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
