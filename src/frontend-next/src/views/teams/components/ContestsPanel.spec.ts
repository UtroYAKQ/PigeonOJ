import { createApp, h, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import ContestsPanel from './ContestsPanel.vue'

const list = vi.hoisted(() => vi.fn())
vi.mock('@/api/teams', () => ({ listTeamContests: list }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))
vi.mock('@/components/common/SearchFilterBar.vue', () => ({ default: { template: '<div><slot name="actions" /></div>' } }))
vi.mock('@/components/common/PaginatedCardGrid.vue', () => ({ default: { props: ['items'], template: '<div><div v-for="item in items" :key="item.id">{{ item.title }}<slot :item="item" /></div></div>' } }))
vi.mock('@/components/contests/ContestCard.vue', () => ({ default: { template: '<div/>' } }))
vi.mock('@/components/teams/RowActions.vue', () => ({ default: { props: ['actions'], template: '<div><button v-for="action in actions" :key="action.key" :disabled="action.disabled" @click="$emit(\'select\', action.key)">{{ action.label }}</button></div>' } }))

let cleanup: (() => void) | undefined
afterEach(() => {
  cleanup?.()
  cleanup = undefined
  list.mockReset()
})

async function mount(initialAdmin: boolean) {
  const isAdmin = ref(initialAdmin)
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<div/>' } }, { path: '/teams/:teamId/contests/:cid/tools', component: { template: '<div/>' } }] })
  await router.push('/')
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({ render: () => h(ContestsPanel, { teamId: 'team', isAdmin: isAdmin.value }) })
  app.use(router)
  app.mount(host)
  cleanup = () => { app.unmount(); host.remove() }
  return { host, isAdmin, router }
}

describe('role-based team contest list', () => {
  it.each([true, false])('uses the correct server scope without a toggle (admin: %s)', async (admin) => {
    list.mockResolvedValue({ items: [{ title: 'Listed contest' }], total: 1 })
    const { host } = await mount(admin)
    await vi.waitFor(() => expect(host.textContent).toContain('Listed contest'))
    expect(list).toHaveBeenCalledExactlyOnceWith('team', expect.objectContaining({ manage: admin ? true : undefined }))
    expect(host.textContent).not.toContain('contests.invite.normalList')
    expect(host.textContent).not.toContain('contests.invite.manageList')
    expect(host.textContent?.includes('teams.space.createContest')).toBe(admin)
  })

  it('discards stale manager results if the role changes', async () => {
    let completeManager!: (value: { items: { title: string }[]; total: number }) => void
    list.mockImplementationOnce(() => new Promise(resolve => { completeManager = resolve }))
    list.mockResolvedValueOnce({ items: [{ title: 'Listed contest' }], total: 1 })
    const { host, isAdmin } = await mount(true)
    await vi.waitFor(() => expect(list).toHaveBeenCalledTimes(1))
    isAdmin.value = false
    await vi.waitFor(() => expect(host.textContent).toContain('Listed contest'))
    completeManager({ items: [{ title: 'Hidden contest' }], total: 1 })
    await new Promise(resolve => setTimeout(resolve, 0))
    expect(host.textContent).not.toContain('Hidden contest')
    expect(list).toHaveBeenLastCalledWith('team', expect.objectContaining({ manage: undefined }))
  })

  it.each(['scheduled', 'running', 'finished'])('opens the same settings page for a %s team contest', async (status) => {
    list.mockResolvedValue({ items: [{ id: 'contest', title: 'Listed contest', status }], total: 1 })
    const { host, router } = await mount(true)
    await vi.waitFor(() => expect(host.textContent).toContain('contests.detail.manage'))
    expect(host.textContent).not.toContain('contests.tools.title')
    const action = [...host.querySelectorAll('button')].find(button => button.textContent === 'contests.detail.manage')
    expect(action?.disabled).toBe(false)
    action?.click()
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/teams/team/contests/contest/tools'))
  })

})
