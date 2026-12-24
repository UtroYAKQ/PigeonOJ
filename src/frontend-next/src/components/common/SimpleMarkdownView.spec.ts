import { createApp, h, nextTick, ref } from 'vue'
import { expect, it, vi } from 'vitest'
import SimpleMarkdownView from './SimpleMarkdownView.vue'

it('uses the full formula renderer for math in announcements without changing plain text', async () => {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const source = ref('Plain **announcement**')
  const app = createApp({ render: () => h(SimpleMarkdownView, { source: source.value }) })
  try {
    app.mount(host)
    await vi.dynamicImportSettled()
    await vi.waitFor(() => expect(host.querySelector('strong')?.textContent).toBe('announcement'))
    source.value = '$x^2$'
    await nextTick()
    await vi.dynamicImportSettled()
    await vi.waitFor(() => expect(host.querySelector('.katex')).toBeTruthy())
    source.value = 'Back to plain'
    await nextTick()
    await vi.waitFor(() => expect(host.textContent?.trim()).toBe('Back to plain'))
  } finally {
    app.unmount()
    host.remove()
  }
})
