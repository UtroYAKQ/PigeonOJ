import { createApp, nextTick } from 'vue'
import { expect, it, vi } from 'vitest'
import Preferences from './Preferences.vue'
import { inbox } from '@/api/inbox'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/inbox', () => ({
  inbox: { settings: vi.fn(), blocks: vi.fn(), block: vi.fn(), save: vi.fn() },
}))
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

it('keeps the settings layout visible while loading', async () => {
  const initial = {
    solution_comment: true,
    plaza_comment: true,
    comment_reply: true,
    receive: 'all' as const,
  }
  let release!: () => void
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  vi.mocked(inbox.settings).mockImplementation(async () => {
    await gate
    return initial
  })
  vi.mocked(inbox.blocks).mockImplementation(async () => {
    await gate
    return []
  })
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(Preferences)
  app.mount(host)
  try {
    expect(host.querySelector('[role="status"]')?.textContent).toContain('common.loading')
    expect(host.textContent).toContain('inbox.events')
    expect(host.textContent).toContain('inbox.privacy')
    expect(host.textContent).toContain('inbox.blocks')
    expect(host.querySelectorAll('[role=switch]')).toHaveLength(0)
    release()
    await vi.waitFor(() => expect(host.querySelectorAll('[role=switch]')).toHaveLength(3))
    expect(host.querySelector('[role="status"]')).toBeNull()
  } finally {
    app.unmount()
    host.remove()
  }
})

it('paginates the blocklist and clamps the page after unblocking the last entry', async () => {
  const initial = {
    solution_comment: true,
    plaza_comment: true,
    comment_reply: true,
    receive: 'all' as const,
  }
  const people = Array.from({ length: 21 }, (_, i) => ({
    id: `u-${i + 1}`,
    nickname: `用户${i + 1}`,
    avatar_url: null,
  }))
  vi.mocked(inbox.settings).mockResolvedValue(initial)
  vi.mocked(inbox.blocks).mockResolvedValue(people)
  vi.mocked(inbox.block).mockResolvedValue(undefined as never)
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(Preferences)
  app.mount(host)
  const rows = () => Array.from(host.querySelectorAll('.divide-y > div'))
  const unblockButtons = () =>
    Array.from(host.querySelectorAll('button')).filter(
      (button) => button.textContent?.trim() === 'inbox.unblock',
    )
  try {
    await vi.waitFor(() => expect(rows()).toHaveLength(20))
    expect(rows()[0].textContent).toContain('用户1')
    Array.from(host.querySelectorAll('button'))
      .find((button) => button.textContent?.trim() === '2')!
      .click()
    await nextTick()
    expect(rows()).toHaveLength(1)
    expect(rows()[0].textContent).toContain('用户21')
    unblockButtons()[0].click()
    await vi.waitFor(() => expect(rows()).toHaveLength(20))
    expect(inbox.block).toHaveBeenCalledWith('u-21', false)
    expect(rows()[0].textContent).toContain('用户1')
  } finally {
    app.unmount()
    host.remove()
  }
})
