import { createApp } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { getUserPublicActivity } from '@/api/users'
import { i18n } from '@/i18n'
import ProfileActivityLayout from './ProfileActivityLayout.vue'
import PublicGalaxyPanel from './PublicGalaxyPanel.vue'

// 保留真实日期格与无障碍标签，跳过数百个与着色无关的浮层。
vi.mock('@/components/ui/tooltip', async (original) => ({
  ...(await original<typeof import('@/components/ui/tooltip')>()),
  TooltipHint: { inheritAttrs: false, template: '<slot />' },
}))

vi.mock('@/api/users', () => ({ getUserPublicActivity: vi.fn() }))

const zero = {
  solved_problems: 0,
  total_submissions: 0,
  accepted_submissions: 0,
  pass_rate: 0,
  active_days: 0,
}
const cell = 'span.aspect-square[aria-label]:not([title])'
const activeCell = `${cell}:not(.bg-muted)`

describe('public profile activity', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 17))
  })

  afterEach(() => vi.useRealTimers())

  it('shows the uncolored heatmap instead of the no-submissions text', async () => {
    vi.mocked(getUserPublicActivity).mockResolvedValue({ summary: zero, activity: [] })
    const host = document.createElement('div')
    const app = createApp(PublicGalaxyPanel, { userId: 'empty' }).use(i18n)
    app.mount(host)
    try {
      await vi.waitFor(() => expect(host.querySelectorAll(cell).length).toBeGreaterThan(360))
      expect(host.querySelector(activeCell)).toBeNull()
      expect(host.textContent).toContain('题海星图')
      expect(host.textContent).not.toContain('还没有提交记录')
      const rings = [...host.querySelectorAll<HTMLElement>('[data-slot="profile-stat-ring"]')]
      expect(rings).toHaveLength(2)
      for (const ring of rings) {
        expect(ring.querySelector('.tabular-nums')?.textContent).toBe('0')
        expect(ring.style.background).toBe('var(--muted)')
      }
    } finally {
      app.unmount()
    }
  })

  it('still colors activity when a public profile has records', async () => {
    vi.mocked(getUserPublicActivity).mockResolvedValue({
      summary: {
        solved_problems: 1,
        total_submissions: 3,
        accepted_submissions: 1,
        pass_rate: 33,
        active_days: 1,
      },
      activity: [{ date: '2026-12-17', submissions: 3, accepted: 1 }],
    })
    const host = document.createElement('div')
    const app = createApp(PublicGalaxyPanel, { userId: 'active' }).use(i18n)
    app.mount(host)
    try {
      await vi.waitFor(() => expect(host.querySelectorAll(activeCell)).toHaveLength(1))
      expect(host.querySelector(activeCell)?.getAttribute('aria-label')).toContain('2026-12-17')
    } finally {
      app.unmount()
    }
  })

  it('uses the uncolored date grid by default in the shared layout for loaded zero stats', () => {
    const host = document.createElement('div')
    const app = createApp(ProfileActivityLayout, { summary: zero, activity: [] }).use(i18n)
    app.mount(host)
    try {
      expect(host.textContent).not.toContain('还没有提交记录')
      expect(host.querySelectorAll(cell).length).toBeGreaterThan(360)
      expect(host.querySelector(activeCell)).toBeNull()
    } finally {
      app.unmount()
    }
  })
})
