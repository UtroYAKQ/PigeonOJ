import { createPinia, setActivePinia } from 'pinia'
import { expect, it } from 'vitest'
import indexHtml from '../../index.html?raw'
import { useAppStore } from '@/stores/app'
import { applyFavicon } from '@/utils/favicon'
import { setDocumentTitle } from './guards'

it('keeps the initial home title after routing and respects custom site names', () => {
  setActivePinia(createPinia())
  const page = new DOMParser().parseFromString(indexHtml, 'text/html')
  setDocumentTitle({ titleKey: 'nav.home' })
  expect(document.title).toBe(page.title)
  expect(page.querySelector('meta[property="og:title"]')?.getAttribute('content')).toBe(page.title)
  useAppStore().siteConfig.name = 'Demo'
  setDocumentTitle({ titleKey: 'nav.home' })
  expect(document.title).toMatch(/^Demo - /)
  setDocumentTitle({ title: '题库' })
  expect(document.title).toBe('题库 · Demo')
})

it('restores the single static favicon when a custom logo is cleared', () => {
  const page = new DOMParser().parseFromString(indexHtml, 'text/html')
  const icons = page.querySelectorAll<HTMLLinkElement>('link[rel="icon"]')
  expect(icons).toHaveLength(1)
  const icon = document.head.appendChild(icons[0]!)
  try {
    applyFavicon('/api/v1/files/site/logo/demo.png')
    expect(icon.getAttribute('href')).toBe('/api/v1/files/site/logo/demo.png')
    applyFavicon('')
    expect(icon.getAttribute('href')).toBe('/favicon.ico')
  } finally {
    icon.remove()
  }
})
