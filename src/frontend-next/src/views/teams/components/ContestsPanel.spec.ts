import { createApp, h, ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import ContestsPanel from './ContestsPanel.vue'

const list = vi.hoisted(() => vi.fn())
vi.mock('@/api/teams', () => ({ listTeamContests: list }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))
vi.mock('@/components/common/SearchFilterBar.vue', () => ({ default: { template: '<div><slot name="actions" /></div>' } }))
vi.mock('@/components/common/PaginatedCardGrid.vue', () => ({ default: { props: ['items'], template: '<div>{{ items.map(item => item.title).join(",") }}</div>' } }))
vi.mock('@/components/contests/ContestCard.vue', () => ({ default: { template: '<div/>' } }))
vi.mock('@/components/teams/RowActions.vue', () => ({ default: { template: '<div/>' } }))

let cleanup: (() => void) | undefined
afterEach(() => {
  cleanup?.()
  cleanup = undefined
  list.mockReset()
})

async function mount(initialAdmin: boolean) {
  const isAdmin = ref(initialAdmin)
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<div/>' } }] })
  await router.push('/')
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({ render: () => h(ContestsPanel, { teamId: 'team', isAdmin: isAdmin.value }) })
  app.use(router)
  app.mount(host)
  cleanup = () => { app.unmount(); host.remove() }
  return { host, isAdmin }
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
})
