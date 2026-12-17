import { createApp, h, nextTick, ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { TooltipProvider } from '@/components/ui/tooltip'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/files', () => ({ uploadImage: vi.fn() }))
vi.mock('@/utils/feedback', () => ({
  message: { warning: vi.fn(), error: vi.fn(), success: vi.fn() },
}))

import BannerListEditor from './BannerListEditor.vue'
import type { BannerDraft } from './banners'

function mountInForm(initial: BannerDraft[] = []) {
  const banners = ref(initial)
  const host = document.createElement('div')
  document.body.appendChild(host)
  let submits = 0
  const app = createApp({
    render: () =>
      h(
        'form',
        {
          onSubmit: (event: Event) => {
            event.preventDefault()
            submits += 1
          },
        },
        h(TooltipProvider, null, {
          default: () =>
            h(BannerListEditor, {
              modelValue: banners.value,
              'onUpdate:modelValue': (value: BannerDraft[]) => {
                banners.value = value
              },
            }),
        }),
      ),
  })
  app.mount(host)
  return {
    host,
    banners,
    submits: () => submits,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('BannerListEditor', () => {
  it('adds a banner without submitting the surrounding config form', async () => {
    const { host, submits, unmount } = mountInForm()
    const addButton = [...host.querySelectorAll('button')].find((button) =>
      button.textContent?.includes('config.addBanner'),
    )

    expect(addButton?.getAttribute('type')).toBe('button')
    addButton!.click()
    await nextTick()

    expect(submits()).toBe(0)
    expect(host.querySelectorAll('input').length).toBeGreaterThan(0)
    unmount()
  })

  it('keeps edited title and link with their image when reordering without submitting', async () => {
    const { host, banners, submits, unmount } = mountInForm([
      { title: 'A', link: '/a', image: '/a.png' },
      { title: 'B', link: '/b', image: '/b.png' },
    ])
    const firstTitle = host.querySelector<HTMLInputElement>(
      'input[aria-label="config.bannerTitle"]',
    )!
    const firstLink = host.querySelector<HTMLInputElement>('input[aria-label="config.bannerLink"]')!
    try {
      firstTitle.value = 'Edited banner'
      firstTitle.dispatchEvent(new Event('input', { bubbles: true }))
      await nextTick()
      firstLink.value = '/contests'
      firstLink.dispatchEvent(new Event('input', { bubbles: true }))
      await nextTick()
      host
        .querySelector<HTMLButtonElement>('button[aria-label="problemSets.detail.orderLabel ↓"]')!
        .click()
      await nextTick()

      expect(banners.value).toEqual([
        { title: 'B', link: '/b', image: '/b.png' },
        { title: 'Edited banner', link: '/contests', image: '/a.png' },
      ])
      expect(submits()).toBe(0)
    } finally {
      unmount()
    }
  })
})
