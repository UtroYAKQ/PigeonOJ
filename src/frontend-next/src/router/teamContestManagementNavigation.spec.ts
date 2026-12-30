import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { frontRoutes } from './routes/front'
import { adminRoutes } from './routes/admin'

describe('team contest management navigation', () => {
  it('redirects the former real-board URL into the protected management tab while preserving team identity', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/', children: [...frontRoutes, ...adminRoutes] }],
    })
    for (const record of router.getRoutes()) {
      if (record.components?.default) record.components.default = { render: () => null }
    }
    await router.push('/teams/team-a/contests/contest-a/board?foo=1#rank')
    expect(router.currentRoute.value.name).toBe('team-contest-tools')
    expect(router.currentRoute.value.path).toBe('/teams/team-a/contests/contest-a/tools')
    expect(router.currentRoute.value.query).toEqual({ foo: '1', tab: 'board' })
    expect(router.currentRoute.value.hash).toBe('#rank')
    expect(router.currentRoute.value.params).toMatchObject({ teamId: 'team-a', cid: 'contest-a' })
    expect(router.currentRoute.value.meta).toMatchObject({ requiresAuth: true, contextPage: true, hidden: true })
    expect(router.resolve('/admin/contests/contest-a/board').name).toBe('admin-contest-board')
    expect(router.resolve('/teams/team-a/contests/contest-a').name).toBe('team-contest-detail')
  })
})
