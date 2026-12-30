import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import TeamInviteView from './TeamInviteView.vue'

const controls = vi.hoisted(() => ({ loggedIn: false, resolve: vi.fn(), apply: vi.fn() }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isLoggedIn: controls.loggedIn }) }))
vi.mock('@/api/teams', () => ({ resolveTeamInvite: controls.resolve, submitTeamApplication: controls.apply }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn(), success: vi.fn() } }))

const invite = { team_id: 'team', team_name: 'Training team', expires_at: '2027-01-02T03:16:00Z' }
let cleanup: (() => void) | undefined
afterEach(() => {
  cleanup?.()
  cleanup = undefined
  controls.loggedIn = false
  controls.resolve.mockReset()
  controls.apply.mockReset()
})

async function mount() {
  const dummy = { template: '<p>Destination</p>' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/teams/invites/:token', component: TeamInviteView },
      { path: '/login', component: dummy },
      { path: '/teams/mine', component: dummy },
    ],
  })
  await router.push('/teams/invites/example')
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({ render: () => h(RouterView) })
  app.use(router)
  app.mount(host)
  cleanup = () => { app.unmount(); host.remove() }
  return { router, host }
}

describe('team invitation landing', () => {
  it('shows one team heading without the redundant invitation badge and retains login redirect', async () => {
    controls.resolve.mockResolvedValue(invite)
    const { router, host } = await mount()
    await vi.waitFor(() => expect(host.querySelector('h1')?.textContent).toContain(invite.team_name))
    expect(host.querySelectorAll('h1')).toHaveLength(1)
    expect(host.textContent).not.toContain('teams.invite.badge')
    expect(host.textContent).toContain('teams.invite.loginRequired')
    expect(host.textContent).toContain('teams.invite.expires')
    host.querySelector('button')!.click()
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/login'))
    expect(router.currentRoute.value.query).toEqual({ redirect: '/teams/invites/example' })
  })

  it('preserves explicit applications and the submitted state', async () => {
    controls.loggedIn = true
    controls.resolve.mockResolvedValue(invite)
    controls.apply.mockResolvedValue(null)
    const { host } = await mount()
    await vi.waitFor(() => expect(host.textContent).toContain('teams.invite.apply'))
    expect(controls.apply).not.toHaveBeenCalled()
    host.querySelector('button')!.click()
    await vi.waitFor(() => expect(host.textContent).toContain('teams.invite.submittedHint'))
    expect(controls.apply).toHaveBeenCalledExactlyOnceWith('team', 'example')
    expect(host.textContent).not.toContain('teams.invite.apply')
  })

  it('preserves the invalid invite retry action', async () => {
    controls.resolve.mockRejectedValueOnce(new Error('Expired')).mockResolvedValueOnce(invite)
    const { host } = await mount()
    await vi.waitFor(() => expect(host.textContent).toContain('teams.invite.invalid'))
    host.querySelector('button')!.click()
    await vi.waitFor(() => expect(host.textContent).toContain(invite.team_name))
    expect(controls.resolve).toHaveBeenCalledTimes(2)
  })
})
