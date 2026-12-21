import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import ContestInviteView from './ContestInviteView.vue'

const controls = vi.hoisted(() => ({ loggedIn: false, redeem: vi.fn() }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isLoggedIn: controls.loggedIn }) }))
vi.mock('@/api/contests', () => ({ redeemContestInviteLink: controls.redeem }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/components/auth/AuthLayout.vue', () => ({
  default: { template: '<main><slot /></main>' },
}))

let cleanup: (() => void) | undefined
afterEach(() => {
  cleanup?.()
  cleanup = undefined
  sessionStorage.clear()
  controls.loggedIn = false
  controls.redeem.mockReset()
})

async function mount(path: string) {
  const dummy = { template: '<p>Destination</p>' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/contest-invite/:contestId', name: 'contest-invite', component: ContestInviteView },
      { path: '/contests/:id', name: 'contest-detail', component: dummy },
      { path: '/teams/:teamId/contests/:cid', name: 'team-contest-detail', component: dummy },
      { path: '/login', name: 'login', component: dummy },
    ],
  })
  await router.push(path)
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({ render: () => h(RouterView) })
  app.use(router)
  app.mount(host)
  cleanup = () => { app.unmount(); host.remove() }
  return { router, host }
}

describe('contest invitation landing', () => {
  it.each([
    [{ contest_type: 'public', team_id: null }, '/contests/round'],
    [{ contest_type: 'team', team_id: 'school' }, '/teams/school/contests/round'],
  ])('uses the server-returned contest context before ordinary contest entry', async (result, destination) => {
    controls.loggedIn = true
    controls.redeem.mockResolvedValue(result)
    const { router } = await mount('/contest-invite/round#token=example')
    await vi.waitFor(() => expect(router.currentRoute.value.fullPath).toBe(destination))
    expect(controls.redeem).toHaveBeenCalledExactlyOnceWith('round', 'example')
    expect(sessionStorage.length).toBe(0)
  })

  it('requires explicit login action and never sends the secret in its redirect', async () => {
    const { router, host } = await mount('/contest-invite/round#token=example')
    await vi.waitFor(() => expect(host.textContent).toContain('contests.invite.signInHint'))
    expect(router.currentRoute.value.fullPath).toBe('/contest-invite/round')
    expect(controls.redeem).not.toHaveBeenCalled()
    expect(sessionStorage.length).toBe(0)
    host.querySelector('button')!.click()
    await vi.waitFor(() => expect(router.currentRoute.value.name).toBe('login'))
    expect(router.currentRoute.value.query).toEqual({ redirect: '/contest-invite/round' })
    expect(router.currentRoute.value.fullPath).not.toContain('example')

    controls.loggedIn = true
    controls.redeem.mockResolvedValue({ contest_type: 'public', team_id: null })
    await router.push('/contest-invite/round')
    await vi.waitFor(() => expect(router.currentRoute.value.fullPath).toBe('/contests/round'))
    expect(controls.redeem).toHaveBeenCalledExactlyOnceWith('round', 'example')
    expect(sessionStorage.length).toBe(0)
  })

  it('does not accept tokens in query parameters', async () => {
    controls.loggedIn = true
    const { router, host } = await mount('/contest-invite/round?token=example')
    await vi.waitFor(() => expect(host.textContent).toContain('contests.invite.invalid'))
    expect(router.currentRoute.value.fullPath).toBe('/contest-invite/round')
    expect(controls.redeem).not.toHaveBeenCalled()
  })
})
