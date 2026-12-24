import { createApp } from 'vue'
import { createI18n } from 'vue-i18n'
import { describe, expect, it, vi } from 'vitest'

import en from '@/i18n/locales/en-US'
import zh from '@/i18n/locales/zh-CN'
import type { ProblemSetDetail } from '@/types'
import ProblemSetOverview from './ProblemSetOverview.vue'

vi.mock('@/components/common/UserProfileLink.vue', () => ({ default: { render: () => null } }))
vi.mock('@/components/common/MarkdownView.vue', () => ({ default: { render: () => null } }))

describe('problem-set personal progress', () => {
  it.each([
    { locale: 'zh-CN', teamId: 't', label: '个人进度（全部来源）' },
    { locale: 'zh-CN', teamId: null, label: '我的进度' },
    { locale: 'en-US', teamId: 't', label: 'My progress (all sources)' },
    { locale: 'en-US', teamId: null, label: 'My progress' },
  ])('labels $locale team=$teamId without changing counts', ({ locale, teamId, label }) => {
    const detail = {
      team_id: teamId, owner_name: '', description: '', created_at: '2026-12-24T00:00:00Z',
    } as ProblemSetDetail
    const host = document.createElement('div')
    const app = createApp(ProblemSetOverview, { detail, solved: 1, total: 1, percent: 100 })
    app.use(createI18n({ legacy: false, locale, messages: { 'zh-CN': zh, 'en-US': en } }))
    app.mount(host)
    try {
      expect(host.textContent).toContain(label)
      expect(host.textContent).toContain('100%')
      expect(host.textContent).toContain('1 / 1')
    } finally {
      app.unmount()
    }
  })
})
