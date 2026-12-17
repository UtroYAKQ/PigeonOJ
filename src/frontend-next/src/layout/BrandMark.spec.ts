import { createPinia } from 'pinia'
import { createApp, nextTick } from 'vue'
import { describe, expect, it } from 'vitest'

import { useAppStore } from '@/stores/app'

import BrandMark from './BrandMark.vue'

const customLogo = 'https://example.test/custom.png'
const alternateLogo = '/api/v1/files/site/logo/new.png'

function mountLogo(logo: string) {
  const host = document.createElement('div')
  const pinia = createPinia()
  const store = useAppStore(pinia)
  store.siteConfig.logo = logo
  const app = createApp(BrandMark).use(pinia)
  app.mount(host)
  return { store, image: () => host.querySelector('img')!, unmount: () => app.unmount() }
}

describe('BrandMark', () => {
  it.each(['', 'not-an-image-url'])('uses the built-in PNG for an unset or invalid URL (%s)', (logo) => {
    const mark = mountLogo(logo)
    try {
      expect(mark.image().getAttribute('src')).toMatch(/^data:image\/png;base64,iVBOR/)
      expect(mark.image().alt).toBe('PigeonOJ')
    } finally {
      mark.unmount()
    }
  })

  it('keeps the custom image unless it fails, then tries later configuration changes', async () => {
    const mark = mountLogo(customLogo)
    try {
      expect(mark.image().getAttribute('src')).toBe(customLogo)
      mark.image().dispatchEvent(new Event('error'))
      await nextTick()
      expect(mark.image().getAttribute('src')).toMatch(/^data:image\/png;base64,iVBOR/)

      mark.store.siteConfig.logo = alternateLogo
      await nextTick()
      expect(mark.image().getAttribute('src')).toBe(alternateLogo)
    } finally {
      mark.unmount()
    }
  })
})
