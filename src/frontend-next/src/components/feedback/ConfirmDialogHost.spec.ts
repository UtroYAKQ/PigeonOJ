import { createApp } from 'vue'
import { expect, it, vi } from 'vitest'
import { closeConfirm, confirmDialog } from '@/utils/feedback'
import ConfirmDialogHost from './ConfirmDialogHost.vue'

it('uses the shared viewport-centered confirmation dialog', async () => {
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(ConfirmDialogHost)
  app.mount(host)
  try {
    const confirmed = confirmDialog({ title: 'Confirm', content: 'Confirm action?', negativeText: 'Cancel' })
    await vi.waitFor(() => expect(document.body.querySelector('[role="alertdialog"]')).not.toBeNull())
    const modal = document.body.querySelector<HTMLElement>('[role="alertdialog"]')!
    expect(modal.classList.contains('left-1/2')).toBe(true)
    expect(modal.classList.contains('top-1/2')).toBe(true)
    expect(modal.style.left).toBe('')
    const overlay = document.body.querySelector('[data-slot="alert-dialog-overlay"]')!
    expect(overlay.classList.contains('inset-0')).toBe(true)
    modal.querySelector('button')!.click()
    expect(await confirmed).toBe(false)
  } finally {
    closeConfirm(false)
    app.unmount()
    host.remove()
  }
})
