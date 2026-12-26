import { createApp, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import zhInbox from '@/i18n/locales/zh-CN/inbox'
import enInbox from '@/i18n/locales/en-US/inbox'
import { expect, it, vi } from 'vitest'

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
import { message } from '@/utils/feedback'
import AdminAnnouncementsView from './AdminAnnouncementsView.vue'

it.each([
  ['zh-CN', zhInbox],
  ['en-US', enInbox],
] as const)(
  'uses notification terminology throughout the composer and previews (%s)',
  async (locale, copy) => {
    vi.clearAllMocks()
    const host = document.createElement('div')
    const app = createApp(AdminAnnouncementsView).use(
      createI18n({
        legacy: false,
        locale,
        messages: { 'zh-CN': { inbox: zhInbox }, 'en-US': { inbox: enInbox } },
      }),
    )
    document.body.append(host)
    app.mount(host)
    function button(key: 'preview' | 'confirmPublish') {
      return Array.from(host.querySelectorAll('button')).find(
        (el) => el.textContent?.trim() === copy[key],
      )!
    }
    try {
      const input = host.querySelector('input')!
      const textarea = host.querySelector('textarea')!
      expect(host.textContent).toContain(copy.publish)
      expect(host.textContent).toContain(copy.compose)
      expect(host.textContent).toContain(copy.noticeName)
      expect(host.textContent).toContain(copy.titleLabel)
      expect(host.textContent).toContain(copy.bodyLabel)
      expect(input.placeholder).toBe(copy.subject)
      expect(textarea.placeholder).toBe(copy.body)
      expect(host.textContent).not.toMatch(/公告|announcement/i)
      expect(copy.subject + copy.body).not.toMatch(/公告|announcement/i)
      expect(button('preview').disabled).toBe(true)
      for (const el of [input, textarea]) {
        el.value = el.tagName === 'INPUT' ? ' Update ' : '<b>Hello</b>'
        el.dispatchEvent(new Event('input'))
      }
      await nextTick()
      expect(button('preview').closest('header')).not.toBeNull()
      expect(button('preview').form).toBe(host.querySelector('form'))
      button('preview').click()
      await nextTick()
      expect(inbox.publish).not.toHaveBeenCalled()
      expect(host.textContent).toContain(copy.audience)
      expect(host.textContent).not.toMatch(/公告|announcement/i)
      expect(host.textContent).toContain('<b>Hello</b>')
      expect(host.querySelector('b')).toBeNull()
      button('confirmPublish').click()
      button('confirmPublish').click()
      await nextTick()
      expect(inbox.publish).toHaveBeenCalledExactlyOnceWith('Update', '<b>Hello</b>')
      await vi.waitFor(() => expect(host.querySelector('textarea')?.value).toBe(''))
      expect(message.success).toHaveBeenCalledWith(copy.published)
      expect(copy.published).not.toMatch(/公告|announcement/i)
    } finally {
      app.unmount()
      host.remove()
    }
  },
)
