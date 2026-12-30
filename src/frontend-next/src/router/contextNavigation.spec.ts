import { describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import {
  activeMenu,
  contextRoot,
  postPath,
  profilePath,
  profileSolutionPath,
} from './contextNavigation'
import { buildNavigationCrumbs } from './navigationCrumbs'
import { adminRoutes } from './routes/admin'
import { frontRoutes } from './routes/front'
import { userRoutes } from './routes/user'
import { adminContexts, frontContexts, userContexts } from './routes/relatedPages'

const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/', children: [...frontRoutes, ...adminRoutes, ...userRoutes] }],
})

describe('上下文关联导航', () => {
  it.each([
    ['/admin/submissions?page=3&status=wa', '/admin/submissions', '/admin/submissions'],
    ['/admin/submissions/problems/p/submissions/s', '/admin/submissions', '/admin/submissions'],
    ['/admin/contests/c/board', '/admin/contests/c', '/admin/contests'],
    ['/admin/homeworks/h?tab=roster', '/admin/homeworks', '/admin/homeworks'],
    ['/admin/homeworks/h/problems/p/preview', '/admin/homeworks', '/admin/homeworks'],
    ['/admin/virtual-sessions/v?tab=board', '/admin/virtual-sessions', '/admin/virtual-sessions'],
    ['/admin/teams/t', '/admin/teams', '/admin/teams'],
    ['/contests/c?tab=board', '/contests/c', '/contests'],
    ['/teams/t?tab=members', '/teams/t', '/teams'],
    ['/teams/t/contests/c/problems/p/submissions/s', '/teams/t/contests/c', '/teams'],
    ['/teams/t/sets/s/submissions/a', '/teams/t/sets/s', '/teams'],
    ['/problem-sets/s/problems/p/solutions/x', '/problem-sets/s', '/problem-sets'],
    ['/inbox?unread=1&page=2', '/inbox', '/inbox'],
    ['/plaza/article', '/plaza', '/plaza'],
    ['/orgs/o', '/orgs/o', '/orgs'],
    ['/user/contests/public/c/problems/p', '/user/contests/public/c', '/user'],
    ['/user/contests/team/t/c/submissions/s', '/user/contests/team/t/c', '/user'],
    ['/user/social', '/user', '/user'],
  ])('%s → 用户 → 题解 → 用户 → 帖子，根路径保持稳定', (source, root, menu) => {
    const start = router.resolve(source)
    expect(start.matched.length).toBeGreaterThan(0)
    expect(contextRoot(start)).toBe(root)
    const user = router.resolve(profilePath(start, 'alice'))
    expect(user.fullPath).toBe(`${root}/users/alice`)
    const solution = router.resolve(profileSolutionPath(user, 'p', 's'))
    const author = router.resolve(profilePath(solution, 'bob'))
    expect(author.fullPath).toBe(`${root}/users/bob`)
    const post = router.resolve(postPath(author, 'post'))
    for (const page of [user, solution, author, post]) {
      expect(page.name).toBeDefined()
      expect(page.meta.activeMenu).toBe(menu)
      expect(page.meta.contextPage).toBe(true)
      expect(contextRoot(page)).toBe(root)
      if (menu.startsWith('/admin/')) {
        expect(page.meta.roles).toEqual(['admin'])
        expect(page.meta.requiresAuth).toBe(true)
      }
    }
  })

  it('旧团队引用页转到题单，比赛编排预览走只读路由', () => {
    const route = router.resolve('/teams/t/problems/new')
    const redirect = route.matched.at(-1)?.redirect
    expect(typeof redirect === 'function' && redirect(route, router.currentRoute.value)).toEqual({
      name: 'team-detail', params: { id: 't' }, query: { tab: 'sets' },
    })
    const preview = router.resolve({
      name: 'team-contest-arrange-preview', params: { teamId: 't', cid: 'c', problemId: 'p' },
    })
    expect(preview.fullPath).toBe('/teams/t/contests/c/edit/problems/p/preview')
    expect(preview.meta.requiresAuth).toBe(true)
  })

  it('后台比赛编排题目预览属于当前比赛，并保留管理门禁和编排返回目标', async () => {
    const arrangement = router.resolve('/admin/contests/c/edit/problems')
    expect(arrangement.name).toBe('admin-contest-edit-problems')
    const preview = router.resolve({
      name: 'admin-contest-arrange-preview',
      params: { cid: 'c', problemId: 'p' },
    })
    expect(preview.path).toBe('/admin/contests/c/edit/problems/p/preview')
    expect(preview.matched.at(-2)).toBe(arrangement.matched.at(-2))
    expect(preview.meta).toMatchObject({
      activeMenu: '/admin/contests',
      context: '/admin/contests/:cid',
      requiresAuth: true,
      roles: ['admin'],
    })
    await router.push(preview.fullPath)
    expect(buildNavigationCrumbs(router.currentRoute.value, (key) => key)).toContainEqual(expect.objectContaining({
      label: 'contests.wizard.arrange',
      to: '/admin/contests/c/tools?tab=problems',
    }))
  })

  it('独立编排向导的预览面包屑返回原向导', async () => {
    await router.push('/admin/contests/c/edit/problems/p/preview?from=wizard')
    expect(buildNavigationCrumbs(router.currentRoute.value, (key) => key)).toContainEqual(expect.objectContaining({
      label: 'contests.wizard.arrange',
      to: '/admin/contests/c/edit/problems',
    }))
  })

  it('信箱内帖子和题解详情均为需登录的子路由，评论定位不丢失', () => {
    const inbox = router.resolve('/inbox?unread=1&page=2')
    for (const path of [postPath(inbox, 'a'), profileSolutionPath(inbox, 'p', 's')]) {
      const detail = router.resolve({ path, query: { comment: 'c' } })
      expect(detail.matched.at(-2)?.path).toBe('/inbox')
      expect(detail.meta.requiresAuth).toBe(true)
      expect(detail.query).toEqual({ comment: 'c' })
      expect(router.resolve(path + '/edit').meta.context).toBe('/inbox')
    }
  })

  it('所有声明的上下文均能独立解析，后台保持管理员门禁', () => {
    for (const root of Object.keys({ ...frontContexts, ...adminContexts, ...userContexts })) {
      const base = root.replace(/:\w+/g, '123')
      const user = router.resolve(profilePath({ path: base, meta: { context: root } }, 'alice'))
      expect(user.params.id).toBe('alice')
      for (const path of [profileSolutionPath(user, 'p', 's'), postPath(user, 'post')]) {
        const target = router.resolve(path)
        expect(target.name).toBeDefined()
        expect(target.meta.context).toBe(root)
        expect(target.meta.roles).toEqual(root.startsWith('/admin/') ? ['admin'] : undefined)
      }
    }
  })

  it('团队比赛沿用比赛题解门禁和参数，帖子不触发题解门禁', () => {
    const user = router.resolve('/teams/t/contests/c/users/alice')
    const solution = router.resolve(profileSolutionPath(user, 'p', 's'))
    expect(solution.meta.contestGate).toBe(true)
    expect(solution.params).toMatchObject({ teamId: 't', cid: 'c', solutionId: 's' })
    expect(router.resolve(postPath(user, 'post')).meta.contestGate).toBeFalsy()
  })

  it('兼容旧链接、标准资源路径和编辑页', () => {
    expect(router.resolve('/users/u').name).toBe('user-public-profile')
    expect(router.resolve('/admin/users/u').name).toBe('admin-user-profile')
    expect(router.resolve('/admin/solutions/s').name).toBe('admin-solution-detail')
    expect(router.resolve('/admin/plaza/p').name).toBe('admin-plaza-detail')
    expect(router.resolve('/admin/contests/c/submissions/s').meta.roles).toEqual(['admin'])
    expect(router.resolve('/user/contests/team/t/c/problems/p/solutions/s').meta.contestGate).toBe(
      true,
    )
    expect(router.resolve('/user/contests/public/c/problems/p/submissions/s').params).toMatchObject(
      {
        cid: 'c',
        problemId: 'p',
        id: 's',
      },
    )
    expect(router.resolve('/admin/reports/problems/p/preview').meta.activeMenu).toBe(
      '/admin/reports',
    )
    expect(router.resolve('/contests/c/solutions/s/edit').meta.contestGate).toBe(true)
    expect(router.resolve('/problem-sets/s/posts/p/edit').meta.activeMenu).toBe('/problem-sets')
    expect(profilePath(router.resolve('/'), 'a/b')).toBe('/users/a%2Fb')
    expect(profilePath(router.resolve('/admin/users/a'), 'b')).toBe('/admin/users/b')
  })

  it('显式菜单优先，未配置时只按完整路径段匹配', () => {
    const keys = ['/', '/teams', '/admin', '/admin/users']
    expect(activeMenu({ path: '/admin/users/u', meta: {} }, keys)).toBe('/admin/users')
    expect(activeMenu({ path: '/teams-other', meta: {} }, keys)).toBe('/teams-other')
    expect(activeMenu({ path: '/admin/users/u', meta: { activeMenu: '/admin' } }, keys)).toBe(
      '/admin',
    )
  })
})
