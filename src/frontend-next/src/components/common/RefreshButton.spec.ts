import { createApp, h, nextTick, ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import RefreshButton from './RefreshButton.vue'

describe('RefreshButton', () => {
  it('forwards click to the consumer so lists can reload', async () => {
    const onClick = vi.fn()
    const host = document.createElement('div')
    document.body.appendChild(host)

    const app = createApp({
      render: () =>
        h(TooltipProvider, null, {
          default: () => h(RefreshButton, { label: 'Refresh', onClick }),
        }),
    })
    app.use(i18n)
    app.mount(host)

    const button = host.querySelector('button')
    expect(button).not.toBeNull()
    button!.click()
    expect(onClick).toHaveBeenCalledTimes(1)

    app.unmount()
    host.remove()
  })

  it('keeps the same button while busy or disabled and blocks duplicate refresh', async () => {
    const loading = ref(true)
    const disabled = ref(false)
    const onClick = vi.fn()
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp({
      render: () => h(TooltipProvider, null, {
        default: () => h(RefreshButton, { loading: loading.value, disabled: disabled.value, onClick }),
      }),
    })
    app.use(i18n)
    app.mount(host)
    try {
      const button = host.querySelector('button')!
      expect(button.disabled).toBe(true)
      button.click()
      expect(onClick).not.toHaveBeenCalled()
      loading.value = false
      disabled.value = true
      await nextTick()
      expect(host.querySelector('button')).toBe(button)
      expect(button.disabled).toBe(true)
      disabled.value = false
      await nextTick()
      expect(button.disabled).toBe(false)
      button.click()
      expect(onClick).toHaveBeenCalledTimes(1)
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
