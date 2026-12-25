import { createApp, nextTick, reactive } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { counts } from './poll'
import InboxView from './InboxView.vue'

const query = reactive<{ tab?: string }>({})
const replace = vi.fn()

vi.mock('vue-router', () => ({
  useRoute: () => ({ query }),
  useRouter: () => ({ replace }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('./Chats.vue', () => ({ default: { template: '<div />' } }))
vi.mock('./Notices.vue', () => ({ default: { template: '<div />' } }))
vi.mock('./Preferences.vue', () => ({ default: { template: '<div />' } }))
vi.mock('@/api/inbox', () => ({ inbox: { counts: vi.fn() } }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))

describe('InboxView unread tabs', () => {
  it('uses shared category counts, updates after reading, and keeps dots across tab changes', async () => {
    counts.value = undefined
    query.tab = undefined
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp(InboxView)
    app.mount(host)
    const unreadTabs = () =>
      [...host.querySelectorAll('[role=tab]')]
        .filter((tab) => tab.querySelector('.bg-destructive'))
        .map((tab) => tab.textContent?.trim())
    try {
      expect(unreadTabs()).toEqual([])
      counts.value = { interaction: 2, private_message: 1, system: 0, total: 3 }
      await nextTick()
      expect(unreadTabs()).toEqual(['inbox.events inbox.new', 'inbox.chat inbox.new'])
      query.tab = 'chat'
      await nextTick()
      expect(unreadTabs()).toEqual(['inbox.events inbox.new', 'inbox.chat inbox.new'])
      counts.value = { interaction: 0, private_message: 1, system: 3, total: 4 }
      await nextTick()
      expect(unreadTabs()).toEqual(['inbox.chat inbox.new', 'inbox.system inbox.new'])
      counts.value = { interaction: 0, private_message: 0, system: 0, total: 0 }
      await nextTick()
      expect(unreadTabs()).toEqual([])
      expect(host.querySelectorAll('[role=tab]')).toHaveLength(4)
    } finally {
      app.unmount()
      host.remove()
      counts.value = undefined
    }
  })
})
