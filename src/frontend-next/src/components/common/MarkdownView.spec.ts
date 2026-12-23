import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { createApp, h, nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'

import MarkdownView from './MarkdownView.vue'

describe('MarkdownView', () => {
  it('highlights fenced code blocks with highlight.js classes', async () => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp({
      render: () =>
        h(MarkdownView, {
          source: '```cpp\nint main() { return 0; }\n```',
        }),
    })
    app.mount(host)
    await vi.dynamicImportSettled()
    await nextTick()

    expect(host.querySelector('.hljs-keyword')).toBeTruthy()
    expect(host.querySelectorAll('[class*="hljs-"]').length).toBeGreaterThan(0)

    app.unmount()
    host.remove()
  })

  it('shares bounded, aspect-preserving image sizing between statement and preview', () => {
    // jsdom has no layout engine. Verify the real CSS rule used by the rendered
    // Markdown container; visual dimensions are additionally checked in Chromium.
    const mainStyles = readFileSync(resolve('src/assets/main.css'), 'utf8')
    const imageRule = mainStyles.match(/^\.markdown img \{[^}]+\}/m)?.[0]
    expect(imageRule).toBeDefined()
    const style = document.createElement('style')
    style.textContent = imageRule!
    document.head.appendChild(style)
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp({
      render: () => h(MarkdownView, {
        source: '![diagram](/api/v1/files/demo.png)',
        enableHtml: true,
      }),
    })
    try {
      app.mount(host)
      const img = host.querySelector<HTMLImageElement>('.markdown img')!
      expect(img.getAttribute('src')).toBe('/api/v1/files/demo.png?w=960')
      const computed = getComputedStyle(img)
      expect(computed.maxWidth).toBe('min(100%, 400px)')
      expect(computed.maxHeight).toBe('400px')
      expect(computed.height).toBe('auto')
      expect(computed.objectFit).toBe('contain')
    } finally {
      app.unmount()
      host.remove()
      style.remove()
    }
  })
})
