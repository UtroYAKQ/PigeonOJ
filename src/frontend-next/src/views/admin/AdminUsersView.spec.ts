import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import AdminUsersView from './AdminUsersView.vue'

const email = 'sample.user@example.test'
vi.mock('@/api/admin', () => ({
  adminListUsers: async () => ({
    items: [
      {
        id: 'u1',
        nickname: 'Sample User',
        email,
        roles: ['member'],
        status: 'active',
        created_at: '2026-01-01T00:00:00Z',
      },
    ],
    total: 1,
  }),
}))

it('reserves space for the email column on narrow screens', async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  await router.push('/admin/users')
  const host = document.createElement('div')
  host.style.width = '360px'
  document.body.appendChild(host)
  const app = createApp({
    render: () => h(TooltipProvider, null, { default: () => h(AdminUsersView) }),
  })
    .use(router)
    .use(i18n)

  try {
    app.mount(host)
    await vi.waitFor(() =>
      expect(host.querySelector('tbody td:nth-child(3)')?.textContent).toContain(email),
    )
    const table = host.querySelector<HTMLElement>('[data-slot="table-container"]')!
    const fixedWidths = Array.from(table.querySelectorAll('col'), (col) =>
      Number.parseFloat(col.style.width),
    )
    expect(fixedWidths[2]).toBeNaN()
    expect(fixedWidths.filter(Number.isNaN)).toHaveLength(1)

    // jsdom 不计算表格布局，根据列宽配置计算弹性邮箱列的剩余空间。
    const fixedWidth = fixedWidths.reduce((sum, width) => sum + (width || 0), 0)
    expect(Number.parseFloat(table.style.minWidth) - fixedWidth).toBeGreaterThanOrEqual(200)
  } finally {
    app.unmount()
    host.remove()
  }
})
