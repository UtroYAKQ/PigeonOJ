import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { describe, expect, it, vi } from 'vitest'
import en from '@/i18n/locales/en-US'
import zh from '@/i18n/locales/zh-CN'
import { adminGetOrg } from '@/api/admin'
import { getOrg } from '@/api/orgs'
import { useUserStore } from '@/stores/user'
import type { OrgDetail, TeamDetail, User } from '@/types'
import TeamHeader from '@/views/teams/components/TeamHeader.vue'
import OrgDetailView from './OrgDetailView.vue'

vi.mock('@/api/orgs', () => ({ getOrg: vi.fn() }))
vi.mock('@/api/admin', () => ({ adminGetOrg: vi.fn() }))
vi.mock('./components/OrgMembersPanel.vue', () => ({ default: { render: () => null } }))
vi.mock('./components/OrgTeamsPanel.vue', () => ({ default: { render: () => null } }))
vi.mock('./components/OrgProblemsPanel.vue', () => ({ default: { render: () => null } }))
vi.mock('./components/OrgSetsPanel.vue', () => ({ default: { render: () => null } }))
vi.mock('./components/OrgSettingsPanel.vue', () => ({ default: { render: () => null } }))

const org: OrgDetail = {
  id: 'org1', name: '示例组织', description: null, avatar_url: null,
  created_at: '2026-12-01T00:00:00Z', created_by: 'user1',
  status: 'active', disbanded_at: null, my_role: null, member_count: 2, team_count: 0,
}
const team: TeamDetail = {
  id: 'team1', name: '示例团队', description: null, avatar_url: null,
  created_at: '2026-12-01T00:00:00Z', creator_id: 'user1',
  status: 'active', disbanded_at: null, my_role: 'member', member_count: 2, visibility: 'private',
}

const makeI18n = () => createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh, 'en-US': en } })
function headingLabels(host: HTMLElement) {
  return Array.from(host.querySelector('h1')?.parentElement?.querySelectorAll('[data-slot="badge"]') ?? [],
    (badge) => badge.textContent?.trim())
}

describe('frontend organization and team identity tags', () => {
  it.each([
    { title: 'site admin without membership', siteAdmin: true, role: null, status: 'active', adminMode: false, expected: [], settings: true },
    { title: 'actual member with site admin rights', siteAdmin: true, role: 'member', status: 'active', adminMode: false, expected: ['成员'], settings: true },
    { title: 'org administrator', siteAdmin: false, role: 'admin', status: 'active', adminMode: false, expected: ['组织管理员'], settings: true },
    { title: 'ordinary member', siteAdmin: false, role: 'member', status: 'active', adminMode: false, expected: ['成员'], settings: false },
    { title: 'disbanded organization', siteAdmin: true, role: null, status: 'disbanded', adminMode: false, expected: ['已解散'], settings: true },
    { title: 'admin management keeps status', siteAdmin: true, role: null, status: 'active', adminMode: true, expected: ['正常'], settings: true },
  ] as const)('$title', async (entry) => {
    const detail: OrgDetail = { ...org, status: entry.status, my_role: entry.role }
    vi.mocked(getOrg).mockResolvedValue(detail)
    vi.mocked(adminGetOrg).mockResolvedValue(detail as Awaited<ReturnType<typeof adminGetOrg>>)
    const path = entry.adminMode ? '/admin/orgs/org1' : '/orgs/org1'
    const router = createRouter({ history: createMemoryHistory(), routes: [
      { path: entry.adminMode ? '/admin/orgs/:id' : '/orgs/:orgId', component: OrgDetailView },
    ] })
    await router.push(path)
    const pinia = createPinia()
    useUserStore(pinia).user = { id: 'user1', roles: entry.siteAdmin ? ['admin'] : ['user'] } as User
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp(OrgDetailView).use(router).use(pinia).use(makeI18n())
    app.mount(host)
    try {
      await vi.waitFor(() => expect(host.querySelector('h1')?.textContent).toContain(org.name))
      expect(headingLabels(host)).toEqual(entry.expected)
      expect(Array.from(host.querySelectorAll('nav button')).some((b) => b.textContent?.includes('组织设置'))).toBe(entry.settings)
    } finally {
      app.unmount()
      host.remove()
    }
  })

  it.each(['private', 'public'] as const)('keeps team role, hides %s access policy', (visibility) => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp({ render: () => h(TeamHeader, {
      team: { ...team, visibility }, isAdmin: false, isCreator: false,
    }) }).use(makeI18n())
    app.mount(host)
    try {
      expect(headingLabels(host)).toEqual(['成员'])
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
