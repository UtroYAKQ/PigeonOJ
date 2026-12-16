import { createApp, nextTick } from 'vue'
import { expect, it, vi } from 'vitest'
import Preferences from './Preferences.vue'
import { inbox } from '@/api/inbox'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/inbox', () => ({ inbox: { settings: vi.fn(), blocks: vi.fn(), save: vi.fn() } }))
vi.mock('@/utils/feedback', () => ({ message: { success: vi.fn(), error: vi.fn() } }))
vi.mock('@/components/common/BaseAvatar.vue', () => ({ default: { template: '<span />' } }))

it('restores unsaved changes and submits the chosen notification and privacy settings', async () => {
  const initial = {
    solution_comment: true,
    plaza_comment: true,
    comment_reply: true,
    receive: 'all' as const,
  }
  vi.mocked(inbox.settings).mockResolvedValue(initial)
  vi.mocked(inbox.blocks).mockResolvedValue([])
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(Preferences)
  app.mount(host)
  try {
    await vi.waitFor(() => expect(host.querySelectorAll('[role=switch]')).toHaveLength(3))
    const save = host.querySelector<HTMLButtonElement>('button[type=submit]')!
    const toggle = host.querySelector<HTMLButtonElement>('#plaza_comment')!
    expect(save.disabled).toBe(true)
    toggle.click()
    await nextTick()
    expect(save.disabled).toBe(false)
    Array.from(host.querySelectorAll('button'))
      .find((b) => b.textContent?.trim() === 'inbox.reset')!
      .click()
    await nextTick()
    expect(save.disabled).toBe(true)
    toggle.click()
    host.querySelector<HTMLButtonElement>('#receive-following')!.click()
    await nextTick()
    save.click()
    expect(inbox.save).toHaveBeenCalledWith({
      ...initial,
      plaza_comment: false,
      receive: 'following',
    })
  } finally {
    app.unmount()
    host.remove()
  }
})
