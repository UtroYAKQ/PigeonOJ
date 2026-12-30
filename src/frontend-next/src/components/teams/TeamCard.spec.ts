import { createApp, h } from 'vue'
import { describe, expect, it, vi } from 'vitest'

import { i18n } from '@/i18n'
import type { TeamSummary } from '@/types'
import TeamCard from './TeamCard.vue'

const baseTeam: TeamSummary = {
  id: 'grid-team',
  name: '团队卡片',
  description: '网格卡片上不显示这段简介',
  avatar_url: null,
  created_at: '2026-12-10T00:00:00Z',
  member_count: 12,
  my_role: null,
}

describe('TeamCard grid', () => {
  it.each(['admin', null] as const)('places the actual role below the title (%s)', (myRole) => {
    const team = { ...baseTeam, my_role: myRole }
    const onOpen = vi.fn()
    const host = document.createElement('div')
    const app = createApp({
      render: () => h(TeamCard, { team, mineOnly: false, applied: false, onOpen }),
    })
    app.use(i18n)
    app.mount(host)

    try {
      const title = host.querySelector('h3')!
      expect(title.textContent).toContain(team.name)
      expect(title.nextElementSibling?.textContent?.trim()).toBe(
        myRole ? '管理员' : '',
      )
      expect(host.textContent).not.toContain(team.description)
      expect(host.textContent).toContain('12 位成员')
      host.querySelector<HTMLElement>('[role="button"]')!.click()
      expect(onOpen).toHaveBeenCalledWith(team)
    } finally {
      app.unmount()
    }
  })
})

describe('TeamCard application reminders', () => {
  it.each([['creator', 2, true], ['admin', 1, true], ['member', 3, false], [null, 3, false], ['admin', 0, false]] as const)(
    'renders a dot only for a managing member with pending requests (%s, %s)',
    (role, count, visible) => {
      const host = document.createElement('div')
      const app = createApp({ render: () => h(TeamCard, {
        team: { ...baseTeam, my_role: role, pending_application_count: count }, mineOnly: false, applied: false,
      }) })
      app.use(i18n)
      app.mount(host)
      try { expect(Boolean(host.querySelector('[role="status"].bg-destructive'))).toBe(visible) }
      finally { app.unmount() }
    },
  )
})
