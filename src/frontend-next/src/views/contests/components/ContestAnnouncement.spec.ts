import { createApp, h, nextTick, ref, shallowRef } from 'vue'
import { useDocumentVisibility, useElementVisibility, useWindowFocus } from '@vueuse/core'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@vueuse/core', () => ({ useDocumentVisibility: vi.fn(), useElementVisibility: vi.fn(), useWindowFocus: vi.fn() }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/components/common/MarkdownView.vue', () => ({ default: { props: ['source'], template: '<div>{{ source }}</div>' } }))
vi.mock('@/components/ui/card', () => ({ Card: { template: '<div><slot /></div>' } }))

import ContestAnnouncement from './ContestAnnouncement.vue'

const seen = () => Object.entries(localStorage).filter(([key]) => key.startsWith('pigeonoj.contest-notice-seen.account-1.contest-1.')).map(([, value]) => value)

describe('ContestAnnouncement read state', () => {
  beforeEach(() => window.localStorage.clear())

  it('marks current versions only when the actual contest overview is visible in the foreground', async () => {
    const visible = shallowRef(false)
    const pageVisibility = ref<DocumentVisibilityState>('visible')
    const focused = ref(true)
    vi.mocked(useWindowFocus).mockReturnValue(focused)
    const contestId = ref<string | undefined>('contest-1')
    const source = ref('First announcement')
    const updatedAt = ref('2026-12-25T08:00:00Z')
    vi.mocked(useElementVisibility as (target: Parameters<typeof useElementVisibility>[0]) => typeof visible).mockReturnValue(visible)
    vi.mocked(useDocumentVisibility).mockReturnValue(pageVisibility)
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp({ setup: () => () => h(ContestAnnouncement, { source: source.value, updatedAt: updatedAt.value, contestId: contestId.value, accountId: 'account-1' }) })
    app.mount(host)
    try {
      expect(seen()).toEqual([])
      pageVisibility.value = 'hidden'
      visible.value = true
      await nextTick()
      expect(seen()).toEqual([])
      pageVisibility.value = 'visible'
      focused.value = false
      await nextTick()
      expect(seen()).toEqual([])
      focused.value = true
      await nextTick()
      expect(seen()).toContain(updatedAt.value)
      contestId.value = undefined
      source.value = 'New announcement in a hidden tab'
      updatedAt.value = '2026-12-25T09:00:00Z'
      await nextTick()
      expect(seen()).toEqual(['2026-12-25T08:00:00Z'])
      contestId.value = 'contest-1'
      visible.value = false
      await nextTick()
      expect(seen()).toEqual(['2026-12-25T08:00:00Z'])
      visible.value = true
      await nextTick()
      expect(seen()).toContain(updatedAt.value)
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
