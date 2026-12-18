import { createApp } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { ContestDetail } from '@/types'
import VirtualEntry from './VirtualEntry.vue'

const { preview, start, push } = vi.hoisted(() => ({
  preview: vi.fn(),
  start: vi.fn(),
  push: vi.fn(),
}))

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))
vi.mock('@/api/virtual', () => ({ duration: () => '02:00:00', virtualApi: () => ({ preview, start }) }))
vi.mock('@/components/common/DateTimeField.vue', () => ({ default: { template: '<input />' } }))
vi.mock('@/components/ui/button', () => ({ Button: { template: '<button><slot /></button>' } }))
vi.mock('@/components/ui/dialog', () => {
  const slot = { template: '<div><slot /></div>' }
  return {
    Dialog: { props: ['open'], template: '<div v-if="open"><slot /></div>' },
    DialogContent: slot,
    DialogDescription: slot,
    DialogFooter: slot,
    DialogHeader: slot,
    DialogTitle: slot,
  }
})

function mountEntry() {
  const host = document.createElement('div')
  const detail = {
    id: 'contest-id',
    title: 'Test contest',
    start_time: '2026-12-12T00:00:00Z',
    end_time: '2026-12-12T02:00:00Z',
    rule_type: 'ACM',
    problems: [],
  } as unknown as ContestDetail
  const app = createApp(VirtualEntry, { detail })
  app.mount(host)
  return {
    buttons: () => [...host.querySelectorAll('button')],
    unmount: () => app.unmount(),
  }
}

beforeEach(() => vi.resetAllMocks())

describe('VirtualEntry', () => {
  it('only offers continuing when a resumable session exists', async () => {
    preview.mockResolvedValue({ active: 'existing-session', solved: 0 })
    const { buttons, unmount } = mountEntry()
    try {
      await vi.waitFor(() => expect(buttons().map((button) => button.textContent?.trim())).toEqual([
        'contests.virtual.resume',
      ]))
      expect(buttons()[0]?.querySelector('svg.lucide-timer')).not.toBeNull()
      buttons()[0]?.click()
      expect(push).toHaveBeenCalledWith({ query: { virtual: 'existing-session' } })
      expect(start).not.toHaveBeenCalled()
    } finally {
      unmount()
    }
  })

  it('opens the server-returned session and switches the entry to continue', async () => {
    preview.mockResolvedValue({ active: null, solved: 0 })
    start.mockResolvedValue({ id: 'server-session' })
    const { buttons, unmount } = mountEntry()
    try {
      await vi.waitFor(() => expect(buttons()[0]?.textContent?.trim()).toBe('contests.virtual.title'))
      buttons()[0]?.click()
      const create = () => buttons().find((button) => button.textContent?.trim() === 'contests.virtual.create')
      await vi.waitFor(() => expect(create()).toBeDefined())
      create()?.click()
      create()?.click()
      await vi.waitFor(() => expect(push).toHaveBeenCalledWith({ query: { virtual: 'server-session' } }))
      expect(start).toHaveBeenCalledTimes(1)
      expect(buttons().map((button) => button.textContent?.trim())).toEqual(['contests.virtual.resume'])
    } finally {
      unmount()
    }
  })
})
