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
    // The text tracks get their own readable minimums; compact metadata stays fixed.
    const widths = Array.from(table.querySelectorAll('col'), (col) => col.style.width)
    expect(widths.map((w, index) => w.includes('cqi') ? index : -1).filter(i => i >= 0))
      .toEqual([1, 2])
    const fixed = widths.filter(w => w.endsWith('px')).reduce((sum, w) => sum + parseFloat(w), 0)
    expect(parseFloat(table.style.minWidth) - fixed).toBe(372)
  } finally {
    app.unmount()
    host.remove()
  }
})
