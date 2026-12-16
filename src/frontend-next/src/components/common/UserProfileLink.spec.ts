import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'
import { adminRoutes } from '@/router/routes/admin'
import UserProfileLink from './UserProfileLink.vue'

vi.mock('@/views/admin/AdminSubmissionsView.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/views/user/UserPublicView.vue', () => ({ default: { template: '<div />' } }))

it('头像和昵称进入对应用户主页，不触发行点击，缺少用户 ID 时只展示文本', async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: {}, children: adminRoutes },
      { path: '/admin/test', component: {} },
      { path: '/users/:id', name: 'user-public-profile', component: {} },
    ],
  })
  await router.push('/')
  const openRow = vi.fn()
  const host = document.createElement('div')
  const app = createApp({
    render: () => h('div', { onClick: openRow }, [
      h(UserProfileLink, { userId: 'one', nickname: '同名' }, () => h('img')),
      h(UserProfileLink, { userId: 'two', nickname: '同名' }),
      h(UserProfileLink, { userId: null, nickname: '已删除' }),
    ]),
  })
  app.use(router).mount(host)
  try {
    const links = host.querySelectorAll('a')
    expect(links).toHaveLength(2)
    expect(links[0]?.getAttribute('aria-label')).toBe('同名')
    expect(links[0]?.classList.contains('hover:text-primary')).toBe(true)
    expect(links[0]?.className).not.toContain('underline')
    expect(links[1]?.className).not.toContain('underline')
    host.querySelector('img')!.click()
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/users/one'))
    links[1]!.click()
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/users/two'))
    const source = '/admin/submissions?page=3&status=wa'
    await router.push(source)
    expect(links[0]?.getAttribute('href')).toBe('/admin/submissions/users/one')
    links[0]!.click()
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/admin/submissions/users/one'))
    expect(router.currentRoute.value.meta.activeMenu).toBe('/admin/submissions')
    router.back()
    await vi.waitFor(() => expect(router.currentRoute.value.fullPath).toBe(source))
    await router.push('/admin/test')
    expect(links[0]?.getAttribute('href')).toBe('/admin/users/one')
    expect(links[1]?.getAttribute('href')).toBe('/admin/users/two')
    links[0]!.click()
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/admin/users/one'))
    const admin = router.currentRoute.value
    expect(admin.name).toBe('admin-user-profile')
    expect(admin.meta.roles).toEqual(['admin'])
    expect(admin.matched.some((record) => record.path === '/admin/users')).toBe(true)
    expect(openRow).not.toHaveBeenCalled()
    expect(host.textContent).toContain('已删除')
  } finally {
    app.unmount()
  }
})
