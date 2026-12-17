import { createApp } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { copyToClipboard } from '@/utils/clipboard'
import { message } from '@/utils/feedback'
import type { Attempt } from '@/api/virtual'
import VirtualShare from './VirtualShare.vue'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('vue-router', () => ({
  useRouter: () => ({
    resolve: ({ path, query }: { path: string; query: { virtual: string } }) => ({
      href: path + '?virtual=' + query.virtual,
    }),
  }),
}))
vi.mock('@/api/http', () => ({ apiRequest: vi.fn() }))
vi.mock('@/utils/clipboard', () => ({ copyToClipboard: vi.fn() }))
vi.mock('@/utils/feedback', () => ({ message: { success: vi.fn() } }))
vi.mock('@/components/ui/tooltip', () => ({
  TooltipHint: { template: '<div><slot /></div>' },
}))
vi.mock('@/components/ui/dialog', () => {
  const slot = { template: '<div><slot /></div>' }
  return {
    Dialog: { props: ['open'], template: '<div v-if="open"><slot /></div>' },
    DialogContent: slot,
    DialogDescription: slot,
    DialogHeader: slot,
    DialogTitle: slot,
  }
})

describe('VirtualShare', () => {
  it('shares from the icon and displays a selectable link only when clipboard access fails', async () => {
    const host = document.createElement('div')
    const session = { id: 's', contest_id: 'c', team_id: 't' } as Attempt
    const app = createApp(VirtualShare, { session })
    app.mount(host)
    try {
      const icon = host.querySelector<HTMLButtonElement>('[aria-label="contests.virtual.share"]')!
      expect(icon.querySelector('svg')).not.toBeNull()
      expect(icon.textContent?.trim()).toBe('')
      vi.mocked(copyToClipboard).mockResolvedValueOnce(true).mockResolvedValueOnce(false)
      icon.click()
      const link = window.location.origin + '/teams/t/contests/c?virtual=s'
      await vi.waitFor(() => expect(message.success).toHaveBeenCalled())
      expect(copyToClipboard).toHaveBeenCalledWith(link)
      expect(host.querySelector('input')).toBeNull()
      icon.click()
      await vi.waitFor(() => expect(host.querySelector('input')?.value).toBe(link))
    } finally {
      app.unmount()
    }
  })
})
