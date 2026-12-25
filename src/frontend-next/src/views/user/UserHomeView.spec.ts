import { createApp, h, nextTick, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import type { UserStats } from '@/types'
import UserHomeView from './UserHomeView.vue'

// Preserve real date cells and labels, omitting popovers unrelated to chart rendering.
vi.mock('@/components/ui/tooltip', async (original) => ({
  ...(await original<typeof import('@/components/ui/tooltip')>()),
  TooltipHint: { inheritAttrs: false, template: '<slot />' },
}))

const zeroStats: UserStats = {
  summary: {
    solved_problems: 0,
    total_submissions: 0,
    accepted_submissions: 0,
    pass_rate: 0,
    active_days: 0,
    bookmark_count: 0,
    contest_count: 0,
  },
  activity: [],
  tag_stats: [],
  language_stats: [],
}

const populatedStats: UserStats = {
  summary: {
    ...zeroStats.summary,
    solved_problems: 2,
    total_submissions: 6,
    accepted_submissions: 3,
    pass_rate: 50,
    active_days: 2,
  },
  activity: [
    { date: '2026-12-16', submissions: 2, accepted: 1 },
    { date: '2026-12-17', submissions: 4, accepted: 2 },
  ],
  tag_stats: [
    { tag: '图论', color: '#22c55e', attempted: 2, solved: 2 },
    { tag: '数学', color: null, attempted: 1, solved: 0 },
  ],
  language_stats: [{ language: 'C++17', count: 4 }, { language: 'Python', count: 2 }],
}

const cell = 'span.aspect-square[aria-label]:not([title])'
const activeCell = `${cell}:not(.bg-muted)`
const ring = '[data-slot="profile-stat-ring"]'

function mount(initialStats: UserStats | null, initialLoading = false) {
  const stats = ref(initialStats)
  const loading = ref(initialLoading)
  const host = document.createElement('div')
  const app = createApp({
    setup: () => () => h(TooltipProvider, null, { default: () => h(UserHomeView) }),
  }).use(i18n)
  app.provide('userStats', stats)
  app.provide('userStatsLoading', loading)
  app.mount(host)
  return { host, stats, loading, unmount: () => app.unmount() }
}

describe('own profile activity charts', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 17))
  })

  afterEach(() => vi.useRealTimers())

  it('keeps the empty date grid and both neutral zero rings without inventing categories', () => {
    const { host, unmount } = mount(zeroStats)
    try {
      expect(host.querySelectorAll(cell).length).toBeGreaterThan(360)
      expect(host.querySelector(activeCell)).toBeNull()
      expect(host.textContent).not.toContain('还没有提交记录')
      const rings = [...host.querySelectorAll<HTMLElement>(ring)]
      expect(rings).toHaveLength(2)
      for (const element of rings) {
        expect(element.querySelector('.tabular-nums')?.textContent).toBe('0')
        expect(element.style.background).toBe('var(--muted)')
      }
      expect(host.querySelector('li')).toBeNull()
      expect(host.textContent).toContain('暂无标签数据')
      expect(host.textContent).toContain('暂无数据')
    } finally {
      unmount()
    }
  })

  it('updates to genuine colored data and retains it during background refresh', async () => {
    const { host, stats, loading, unmount } = mount(zeroStats)
    try {
      stats.value = populatedStats
      await nextTick()
      expect(host.querySelectorAll(activeCell)).toHaveLength(2)
      expect(host.querySelector(activeCell)?.getAttribute('aria-label')).toContain('2026-12-16')
      const rings = [...host.querySelectorAll<HTMLElement>(ring)]
      expect(rings.map(element => element.querySelector('.tabular-nums')?.textContent)).toEqual(['3', '6'])
      expect(rings.every(element => element.style.background.includes('conic-gradient'))).toBe(true)
      expect(host.textContent).toContain('图论')
      expect(host.textContent).toContain('C++17')
      expect(host.textContent).toContain('4 · 67%')
      loading.value = true
      await nextTick()
      expect(host.querySelectorAll(activeCell)).toHaveLength(2)
      expect(host.querySelectorAll(ring)).toHaveLength(2)
    } finally {
      unmount()
    }
  })

  it('distinguishes missing/loading or failed statistics from a real zero', async () => {
    const { host, stats, loading, unmount } = mount(null, true)
    try {
      expect(host.querySelector('.animate-spin')).not.toBeNull()
      expect(host.querySelectorAll(cell)).toHaveLength(0)
      expect(host.querySelectorAll(ring)).toHaveLength(0)
      expect(host.textContent).not.toContain('加载失败')
      loading.value = false
      await nextTick()
      expect(host.textContent).toContain('加载失败，请稍后重试')
      expect(host.querySelectorAll(ring)).toHaveLength(0)
      loading.value = true
      stats.value = zeroStats
      await nextTick()
      expect(host.querySelectorAll(ring)).toHaveLength(2)
      expect(host.textContent).not.toContain('加载失败')
    } finally {
      unmount()
    }
  })
})
