import { createApp, h } from 'vue'
import { describe, expect, it, vi } from 'vitest'

import type { Attempt } from '@/api/virtual'
import { i18n } from '@/i18n'
import ContestCard from './ContestCard.vue'

const start_time = '2026-12-17T00:00:00Z'
const end_time = '2026-12-17T02:00:00Z'

describe('ContestCard', () => {
  it('moves the official contest status below the title and omits its description', () => {
    const contest = {
      title: '周赛卡片',
      status: 'finished' as const,
      start_time,
      end_time,
      description: '不在卡片展示的简介',
      registered_count: 0,
    }
    const host = document.createElement('div')
    const app = createApp({ render: () => h(ContestCard, { contest }) }).use(i18n)
    app.mount(host)
    try {
      const title = host.querySelector('h3')
      expect(title?.textContent?.trim()).toBe(contest.title)
      expect(title?.nextElementSibling?.textContent).toContain('已结束')
      expect(title?.nextElementSibling?.querySelector('[aria-hidden="true"]')).toBeNull()
      expect(host.textContent).not.toContain(contest.description)
      expect(host.textContent).toContain('0 人报名')
    } finally {
      app.unmount()
    }
  })

  it('accepts a virtual attempt unchanged without inventing a registration count', () => {
    const attempt: Attempt = {
      id: 'virtual-attempt',
      contest_id: 'contest',
      title: '虚拟参赛卡片',
      team_id: 'team',
      start_time,
      end_time,
      finished_at: null,
      status: 'running',
      running: true,
    }
    const host = document.createElement('div')
    const open = vi.fn()
    const app = createApp({ render: () => h(ContestCard, { contest: attempt, onOpen: open }) }).use(
      i18n,
    )
    app.mount(host)
    try {
      const status = host.querySelector('h3')?.nextElementSibling
      expect(status?.textContent).toContain('进行中')
      expect(status?.querySelector('[aria-hidden="true"]')).toBeNull()
      expect(host.textContent).not.toContain('人报名')
      host
        .querySelector('[role="button"]')
        ?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
      expect(open).toHaveBeenCalledWith(attempt)
    } finally {
      app.unmount()
    }
  })
})
