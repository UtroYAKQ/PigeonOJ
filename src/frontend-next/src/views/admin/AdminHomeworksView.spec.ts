import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'
import { apiRequest } from '@/api/http'
import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import AdminHomeworksView from './AdminHomeworksView.vue'

vi.mock('@/api/http', () => ({ apiRequest: vi.fn() }))

it('keeps the negative late filter, resets pagination on search and only saves changed settings', async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  await router.push('/admin/homeworks?status=running&late=no&page=2')
  const row = {
    id: 'a',
    title: '基础练习',
    team_name: '二班',
    team_status: 'active',
    starts_at: new Date(Date.now() - 5000).toISOString(),
    due_at: new Date(Date.now() + 86400000).toISOString(),
    allow_late: false,
    show_editorial: false,
    member_count: 23,
    problem_count: 5,
  }
  vi.mocked(apiRequest).mockResolvedValue({ items: [row], total: 21 })
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({
    render: () => h(TooltipProvider, null, { default: () => h(AdminHomeworksView) }),
  })
    .use(router)
    .use(i18n)
  try {
    app.mount(host)
    await vi.waitFor(() => expect(host.textContent).toContain('基础练习'))
    expect(apiRequest).toHaveBeenCalledWith(
      'GET',
      '/admin/homeworks?page=2&page_size=20&status=running&allow_late=false',
    )
    const input = host.querySelector('input')!
    input.value = 'abc'
    input.dispatchEvent(new Event('input', { bubbles: true }))
    input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', bubbles: true }))
    await vi.waitFor(() =>
      expect(apiRequest).toHaveBeenCalledWith(
        'GET',
        '/admin/homeworks?page=1&page_size=20&keyword=abc&status=running&allow_late=false',
      ),
    )
    host.querySelector<HTMLButtonElement>('button[aria-label="作业设置"]')!.click()
    await vi.waitFor(() =>
      expect(document.querySelector<HTMLInputElement>('#admin-hw-start')?.disabled).toBe(true),
    )
    document.querySelector<HTMLButtonElement>('#admin-hw-late')!.click()
    await vi.waitFor(() =>
      expect(document.querySelector<HTMLButtonElement>('form button[type=submit]')?.disabled).toBe(
        false,
      ),
    )
    document.querySelector<HTMLButtonElement>('form button[type=submit]')!.click()
    await vi.waitFor(() =>
      expect(apiRequest).toHaveBeenCalledWith('PATCH', '/admin/homeworks/a', { allow_late: true }),
    )
    expect(router.currentRoute.value.path).toBe('/admin/homeworks')
  } finally {
    app.unmount()
    host.remove()
  }
})
