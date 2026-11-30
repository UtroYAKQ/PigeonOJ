import { createApp, h, nextTick } from 'vue'
import { describe, expect, it } from 'vitest'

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
    await nextTick()
    await nextTick()

    expect(host.querySelector('.hljs-keyword')).toBeTruthy()
    expect(host.querySelectorAll('[class*="hljs-"]').length).toBeGreaterThan(0)

    app.unmount()
    host.remove()
  })
})