import { createApp, nextTick } from 'vue'
import { expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/inbox', () => ({ inbox: { publish: vi.fn(), counts: vi.fn() } }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn(), success: vi.fn() } }))
vi.mock('@/components/ui/dialog', () => {
  const wrap = { template: '<div><slot/></div>' }
  return {
    Dialog: { props: ['open'], template: '<div v-if="open"><slot/></div>' },
    DialogContent: wrap,
    DialogTitle: wrap,
    DialogDescription: wrap,
    DialogHeader: wrap,
    DialogFooter: wrap,
  }
})
import { inbox } from '@/api/inbox'
import AdminAnnouncementsView from './AdminAnnouncementsView.vue'

it('requires preview and confirmation before sending one plain text announcement', async () => {
  const host = document.createElement('div')
  const app = createApp(AdminAnnouncementsView)
  document.body.append(host)
  app.mount(host)
  function button(key: string) {
    return Array.from(host.querySelectorAll('button')).find(
      (el) => el.textContent?.trim() === 'inbox.' + key,
    )!
  }
  try {
    expect(button('preview').disabled).toBe(true)
    for (const input of host.querySelectorAll('input,textarea')) {
      const el = input as HTMLInputElement
      el.value = el.tagName === 'INPUT' ? ' Update ' : '<b>Hello</b>'
      el.dispatchEvent(new Event('input'))
    }
    await nextTick()
    expect(button('preview').closest('header')).not.toBeNull()
    expect(button('preview').form).toBe(host.querySelector('form'))
    button('preview').click()
    await nextTick()
    expect(inbox.publish).not.toHaveBeenCalled()
    expect(host.textContent).toContain('<b>Hello</b>')
    expect(host.querySelector('b')).toBeNull()
    button('confirmPublish').click()
    button('confirmPublish').click()
    await nextTick()
    expect(inbox.publish).toHaveBeenCalledExactlyOnceWith('Update', '<b>Hello</b>')
    await vi.waitFor(() => expect(host.querySelector('textarea')?.value).toBe(''))
  } finally {
    app.unmount()
    host.remove()
  }
})
